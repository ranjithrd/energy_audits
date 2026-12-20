import re
import subprocess
import tempfile
from pathlib import Path

BOILERPLATE = re.compile(
    r"SRIJAN|Technology know-how|PART B: Technical|PART C: Financial|Means of finance|CHECK LIST of"
    r"|Acknowledgement|ABOUT BEE|DECLARATION|Particulars of Promoters|Credit/ Banking facilities",
    re.I,
)


def pdf_pages(pdf_path: Path) -> list[str]:
    """Physical PDF pages, in order. Requires poppler's pdftotext."""
    result = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"], capture_output=True, text=True, check=True
    )
    return result.stdout.split("\f")


def ocr_pages(pdf_path: Path) -> list[str]:
    """For scanned PDFs with no text layer. Requires poppler and tesseract. OCR is slow, so the
    text is cached beside the PDF."""
    cache = pdf_path.with_suffix(".ocr.txt")
    if cache.exists():
        return cache.read_text().split("\f")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "200", "-gray", str(pdf_path), f"{tmp}/p"], check=True)
        pages = [
            subprocess.run(
                ["tesseract", str(image), "-", "--psm", "6"], capture_output=True, text=True, check=True
            ).stdout
            for image in sorted(Path(tmp).glob("p-*.pgm"))
        ]
    cache.write_text("\f".join(pages))
    return pages


def has_text_layer(pages: list[str]) -> bool:
    # Text pages in this corpus average about 2,000 characters; scanned ones have almost none.
    return sum(len(p.strip()) for p in pages) > 100 * len(pages)


def document_pages(pdf_path: Path) -> list[str]:
    pages = pdf_pages(pdf_path)
    return pages if has_text_layer(pages) else ocr_pages(pdf_path)


def is_boilerplate(text: str) -> bool:
    """Contents pages and blank loan forms hold no project data. Annexure IV of the same form is
    kept because it is the only place some reports print yearly DSCR."""
    if "dscr" in text.lower() or "debt service" in text.lower():
        return False
    return len(re.findall(r"\.{8,}", text)) >= 5 or bool(BOILERPLATE.search(text))


def render_for_llm(pages: list[str], keep=lambda text: not is_boilerplate(text)) -> str:
    # Skipped pages keep their numbers, so citations still match the PDF.
    kept = [(i, t) for i, t in enumerate(pages, start=1) if keep(t)]
    return "\n".join(f"<<<PAGE {i}>>>\n{text}" for i, text in kept)


ADDRESS = re.compile(r"pvt|ltd|ph(?:one)?\s*:|mob|e-?mail|fax", re.I)
PAGE_FOOTER = re.compile(r"Page \d+ of \d+")


def is_manual_content(text: str) -> bool:
    """Manuals spend many pages on theory prose and unit address lists. A stricter filter on units
    next to numbers was tried and dropped the summary techno-economics table, so this only removes
    pages with almost no numbers at all."""
    numbers = re.findall(r"\d+(?:\.\d+)?", PAGE_FOOTER.sub("", text))
    return not is_boilerplate(text) and len(ADDRESS.findall(text)) < 6 and len(numbers) >= 3
