"""Read every supported file under data/ into plain-text documents."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from docx import Document as DocxDocument
from openpyxl import load_workbook
from pypdf import PdfReader

SAMPLE_FOOTER = "SAMPLE DATA for development/testing."


@dataclass
class Doc:
    source: str      # path relative to data/
    category: str    # top-level folder, e.g. "visa"
    title: str
    text: str


def _pdf(path: Path) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)


def _docx(path: Path) -> str:
    d = DocxDocument(path)
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


def _rows_to_text(header: list[str], rows: list[list]) -> str:
    lines = []
    for row in rows:
        pairs = [f"{h}: {v}" for h, v in zip(header, row) if v not in (None, "")]
        if pairs:
            lines.append("; ".join(pairs))
    return "\n".join(lines)


def _csv(path: Path) -> str:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return _rows_to_text(rows[0], rows[1:]) if rows else ""


def _xlsx(path: Path) -> str:
    wb = load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        if rows:
            out.append(f"Sheet {ws.title}\n" + _rows_to_text([str(h) for h in rows[0]], rows[1:]))
    return "\n".join(out)


LOADERS = {".pdf": _pdf, ".docx": _docx, ".csv": _csv, ".xlsx": _xlsx, ".txt": lambda p: p.read_text("utf-8"), ".md": lambda p: p.read_text("utf-8")}

# Same content exists in several formats; index one copy to avoid duplicate hits.
SKIP = {
    "packages/packages_master.xlsx",      # CSV is used (also loaded as the structured catalogue)
    "promotions/current_offers.pdf",      # XLSX is used
    "visa/visa_requirements_by_destination.pdf",
    "visa/visa_requirements.csv",          # DOCX is used
    "faqs/faq_complete.pdf",               # TXT + DOCX cover it
    "media/media_manifest.csv",
    # Structured tables answered by exact lookups (knowledge/schedules.py), not text search.
    "flights/flight_schedules.csv",
    "trains/train_schedules.csv",
    "hotels/hotels.csv",
    "buses/bus_schedules.csv",
    "README.md",
}


def indexable_files(data_dir: Path) -> dict[str, Path]:
    """Files the text index covers, keyed by path relative to data/."""
    out = {}
    for path in sorted(data_dir.rglob("*")):
        rel = path.relative_to(data_dir).as_posix()
        if path.is_file() and path.suffix.lower() in LOADERS and rel not in SKIP and not rel.startswith("media/"):
            out[rel] = path
    return out


def load_file(path: Path, rel: str) -> Doc | None:
    text = LOADERS[path.suffix.lower()](path)
    text = "\n".join(l for l in text.splitlines() if SAMPLE_FOOTER not in l and l.strip())
    if not text.strip():
        return None
    category = rel.split("/")[0] if "/" in rel else "general"
    return Doc(source=rel, category=category, title=path.stem.replace("_", " "), text=text)


def load_documents(data_dir: Path) -> list[Doc]:
    return [d for rel, path in indexable_files(data_dir).items() if (d := load_file(path, rel))]
