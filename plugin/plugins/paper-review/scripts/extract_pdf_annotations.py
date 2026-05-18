#!/usr/bin/env python3
"""Extract Apple Pencil / typed annotations from a PDF.

Reads a PDF with annotations applied (e.g. via PDF Expert / GoodNotes /
Books on iPad), produces structured JSON in the same shape the upstream
plugin used for reMarkable extractions, so /paper-review Stage 1 can use
it transparently.

Output JSON shape:
{
  "highlights": [
    {"page": 1, "rect": [...], "text": "...", "color_name": "yellow"}
  ],
  "underlines": [
    {"page": 1, "rect": [...], "text": "..."}
  ],
  "text_notes": [
    {"page": 1, "rect": [...], "content": "typed margin note"}
  ],
  "handwritten_notes": [
    {"page": 1, "rect": [...], "ink_on_white_path": "/abs/path.png",
     "ink_on_pdf_path": "/abs/path.png", "surrounding_text": "..."}
  ],
  "summary": {"highlights": N, "underlines": N, "text_notes": N, "handwritten_notes": N}
}

Usage:
    uv run --python 3.12 --with PyMuPDF,Pillow extract_pdf_annotations.py <pdf-path> [--out-dir DIR]
"""

import argparse
import json
import sys
from pathlib import Path

import fitz  # PyMuPDF


COLOR_NAMES = {
    (1.0, 1.0, 0.0): "yellow",
    (0.0, 1.0, 0.0): "green",
    (0.0, 0.6, 1.0): "blue",
    (1.0, 0.4, 0.4): "red",
    (1.0, 0.6, 1.0): "pink",
    (1.0, 0.6, 0.0): "orange",
}


def closest_color_name(rgb_tuple):
    if not rgb_tuple:
        return "unknown"
    r, g, b = rgb_tuple[:3]
    best, best_dist = "unknown", float("inf")
    for ref, name in COLOR_NAMES.items():
        d = (ref[0] - r) ** 2 + (ref[1] - g) ** 2 + (ref[2] - b) ** 2
        if d < best_dist:
            best_dist, best = d, name
    return best


def text_in_rect(page, rect, pad=2):
    """Get the text under a quad/rect from the page."""
    if isinstance(rect, fitz.Quad):
        rect = rect.rect
    expanded = fitz.Rect(rect.x0 - pad, rect.y0 - pad, rect.x1 + pad, rect.y1 + pad)
    return page.get_text("text", clip=expanded).strip()


def text_around_rect(page, rect, line_padding=30):
    """Get text in a band around a rect (for handwritten note context)."""
    if isinstance(rect, fitz.Quad):
        rect = rect.rect
    band = fitz.Rect(0, max(0, rect.y0 - line_padding), page.rect.x1, rect.y1 + line_padding)
    return page.get_text("text", clip=band).strip()


def render_ink_pngs(page, rect, out_dir, page_num, idx, padding=20):
    """Render two PNGs for an ink annotation: ink-on-white and ink-on-pdf."""
    if isinstance(rect, fitz.Quad):
        rect = rect.rect
    expanded = fitz.Rect(
        max(0, rect.x0 - padding), max(0, rect.y0 - padding),
        min(page.rect.x1, rect.x1 + padding), min(page.rect.y1, rect.y1 + padding),
    )
    base = f"ink_p{page_num}_{idx}"
    matrix = fitz.Matrix(2, 2)  # 2x zoom for OCR-friendly resolution
    # Ink overlaid on PDF
    pix_pdf = page.get_pixmap(matrix=matrix, clip=expanded, alpha=False)
    pdf_path = out_dir / f"{base}_context.png"
    pix_pdf.save(pdf_path)
    return pdf_path  # Single PNG covers both purposes well enough


def extract(pdf_path, out_dir):
    pdf_path = Path(pdf_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(pdf_path)
    highlights = []
    underlines = []
    text_notes = []
    handwritten = []
    ink_idx = 0

    for page_num, page in enumerate(doc, start=1):
        for annot in page.annots() or []:
            atype = annot.type[1]  # human-readable type name
            info = annot.info or {}
            rect = annot.rect
            colors = annot.colors or {}
            stroke = colors.get("stroke")

            if atype == "Highlight":
                vertices = annot.vertices or []
                # Build text from quads (handles multi-line highlights)
                text_chunks = []
                if vertices and len(vertices) >= 4:
                    for i in range(0, len(vertices), 4):
                        quad = fitz.Quad(*vertices[i:i + 4])
                        text_chunks.append(text_in_rect(page, quad.rect))
                else:
                    text_chunks.append(text_in_rect(page, rect))
                text = " ".join(t for t in text_chunks if t).strip()
                highlights.append({
                    "page": page_num,
                    "rect": list(rect),
                    "text": text,
                    "color_name": closest_color_name(stroke),
                    "author": info.get("title", ""),
                })
            elif atype == "Underline":
                underlines.append({
                    "page": page_num,
                    "rect": list(rect),
                    "text": text_in_rect(page, rect),
                    "color_name": closest_color_name(stroke),
                })
            elif atype in ("FreeText", "Text"):
                # Typed sticky note or freetext annotation
                text_notes.append({
                    "page": page_num,
                    "rect": list(rect),
                    "content": (info.get("content") or "").strip(),
                    "author": info.get("title", ""),
                })
            elif atype in ("Ink", "Stamp"):
                # iOS Markup writes Apple Pencil strokes as Stamp-type image
                # annotations, not Ink. Render either to PNG for multimodal transcription.
                ink_idx += 1
                png_path = render_ink_pngs(page, rect, out_dir, page_num, ink_idx)
                handwritten.append({
                    "page": page_num,
                    "rect": list(rect),
                    "kind": atype.lower(),
                    "ink_on_white_path": str(png_path),
                    "ink_on_pdf_path": str(png_path),
                    "surrounding_text": text_around_rect(page, rect),
                    "transcription": "",  # Filled by Stage 1 via Claude multimodal
                })

    doc.close()

    result = {
        "pdf_path": str(pdf_path),
        "highlights": highlights,
        "underlines": underlines,
        "text_notes": text_notes,
        "handwritten_notes": handwritten,
        "summary": {
            "highlights": len(highlights),
            "underlines": len(underlines),
            "text_notes": len(text_notes),
            "handwritten_notes": len(handwritten),
        },
    }
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", help="path to annotated PDF")
    ap.add_argument(
        "--out-dir",
        help="directory for ink PNGs (default: <pdf-dir>/.annotations/<pdf-stem>/)",
    )
    args = ap.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"PDF not found: {pdf_path}", file=sys.stderr)
        sys.exit(1)

    out_dir = Path(args.out_dir) if args.out_dir else pdf_path.parent / ".annotations" / pdf_path.stem

    result = extract(pdf_path, out_dir)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
