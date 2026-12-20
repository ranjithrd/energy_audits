"""Renders the part of a PDF page that holds a cited number, with the number boxed, so a reviewer can
check a value without opening the PDF. Requires poppler (pdftotext, pdftoppm)."""

import base64
import html
import io
import re
import subprocess
import tempfile
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw

from data_pipeline.extraction.checks import _number_in_text

DPI = 110
BAND_POINTS = 90  # context kept above and below the number's line, in PDF points
WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>')


@cache
def _words(pdf: Path, page: int) -> list[tuple[float, float, float, float, str]]:
    out = subprocess.run(
        ["pdftotext", "-f", str(page), "-l", str(page), "-bbox", str(pdf), "-"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [(float(a), float(b), float(c), float(d), html.unescape(t)) for a, b, c, d, t in WORD.findall(out)]


@cache
def _render(pdf: Path, page: int) -> Image.Image:
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(DPI), "-png", str(pdf), f"{tmp}/p"],
            check=True,
        )
        return Image.open(next(Path(tmp).glob("p*.png"))).convert("RGB")


def _locate(pdf: Path, page: int, value: float, quote: str) -> tuple[float, float, float, float] | None:
    hits = [w for w in _words(pdf, page) if _number_in_text(value, w[4])]
    if not hits:
        return None
    # A number can repeat on a page; prefer the one whose line shares most words with the quote.
    quote_words = set(re.findall(r"[a-z]{3,}", quote.lower()))
    words = _words(pdf, page)

    def shared(hit) -> int:
        line = " ".join(w[4] for w in words if abs(w[1] - hit[1]) < 4)
        return len(quote_words & set(re.findall(r"[a-z]{3,}", line.lower())))

    return max(hits, key=shared)[:4]


def _data_uri(image: Image.Image) -> str:
    buffer = io.BytesIO()
    # A small palette keeps 120 snippets to a few MB in one self-contained page.
    image.quantize(colors=32).save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def snippet(pdf: Path, page: int, value: float, quote: str = "") -> str | None:
    """A PNG data URI of the band around `value` on `page`, or None when the number has no text
    position (scanned pages, where only OCR text exists)."""
    box = _locate(pdf, page, value, quote)
    if box is None:
        return None
    image = _render(pdf, page)
    scale = DPI / 72
    x0, y0, x1, y1 = (v * scale for v in box)
    top = max(0, int(y0 - BAND_POINTS * scale))
    bottom = min(image.height, int(y1 + BAND_POINTS * scale))
    band = image.crop((0, top, image.width, bottom))
    ImageDraw.Draw(band).rectangle(
        (x0 - 4, y0 - top - 3, x1 + 4, y1 - top + 3), outline=(220, 38, 38), width=3
    )
    return _data_uri(band)


def page_thumbnail(pdf: Path, page: int) -> str:
    """The whole page, smaller, for values that could not be located."""
    image = _render(pdf, page)
    return _data_uri(image.resize((image.width * 2 // 3, image.height * 2 // 3)))
