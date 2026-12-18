"""Spreadsheets without Excel: XLSX / CSV / TSV reading and writing (openpyxl + csv)."""
from __future__ import annotations

import csv
import datetime as _dt
import io
import re
from pathlib import Path

from ...model import ConversionError
from . import bidi
from .model import Cell, Document, Para, Run, Table
from .readers import decode_text

Sheet = tuple  # (name, rows)  rows = list[list[str]]


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(round(v, 10)).rstrip("0").rstrip(".")
    if isinstance(v, _dt.datetime):
        return v.strftime("%Y-%m-%d") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, _dt.date):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, _dt.time):
        return v.strftime("%H:%M:%S")
    return str(v)


def _trim(rows: list) -> list:
    while rows and not any(c != "" for c in rows[-1]):
        rows.pop()
    width = max((max((i for i, c in enumerate(r) if c != ""), default=-1) + 1 for r in rows), default=0)
    return [r[:width] + [""] * (width - len(r[:width])) for r in rows]


def read_csv(path: Path) -> list[Sheet]:
    text = decode_text(path.read_bytes())
    if path.suffix.lower() == ".tsv":
        delim = "\t"
    else:
        sample = text[:8192]
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delim = ","
    rows = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)]
    return [(path.stem, _trim(rows))]


def read_xlsx(path: Path) -> list[Sheet]:
    import openpyxl
    try:
        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    except Exception as exc:
        raise ConversionError(f"This Excel file could not be opened: {exc}") from exc
    sheets = []
    try:
        for ws in wb.worksheets:
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue
            rows = [[_fmt(c) for c in row] for row in ws.iter_rows(values_only=True)]
            sheets.append((ws.title, _trim(rows)))
    finally:
        wb.close()
    return sheets


def read(path: Path) -> list[Sheet]:
    ext = path.suffix.lower().lstrip(".")
    sheets = read_csv(path) if ext in ("csv", "tsv") else read_xlsx(path)
    if not sheets or not any(rows for _, rows in sheets):
        raise ConversionError("This spreadsheet is empty")
    return sheets


_NUM = re.compile(r"^-?(?:0|[1-9]\d{0,14})(?:\.\d+)?$")


def _coerce(s: str):
    s = s.strip() if isinstance(s, str) else s
    if isinstance(s, str) and _NUM.match(s):
        return float(s) if "." in s else int(s)
    return s


def write_csv(sheets: list[Sheet], dest_dir: Path, stem: str) -> list[Path]:
    """One CSV per sheet (UTF-8 with BOM so Excel shows Arabic correctly)."""
    outs = []
    for i, (name, rows) in enumerate(sheets, 1):
        out = dest_dir / (f"{stem}.csv" if len(sheets) == 1 else f"{_safe(name) or f'sheet{i}'}.csv")
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows(rows)
        outs.append(out)
    return outs


def _safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:60]


def write_xlsx(sheets: list[Sheet], path: Path) -> None:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets:
        ws = wb.create_sheet(title=(_safe(name) or "Sheet")[:31])
        for r in rows:
            ws.append([_coerce(c) for c in r])
        if rows:
            for c in ws[1]:
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor="EEF0F4")
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for ci in range(1, (max(len(r) for r in rows) if rows else 0) + 1):
                longest = max((len(str(r[ci - 1])) for r in rows if ci - 1 < len(r)), default=8)
                ws.column_dimensions[get_column_letter(ci)].width = min(60, max(8, longest + 2))
        sample = " ".join(c for r in rows[:10] for c in r)
        if bidi.has_arabic(sample):
            ws.sheet_view.rightToLeft = True
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str):
                        c.alignment = Alignment(horizontal="right")
    wb.save(str(path))


def to_document(sheets: list[Sheet], title: str = "") -> Document:
    doc = Document(title=title)
    for i, (name, rows) in enumerate(sheets):
        if len(sheets) > 1:
            doc.add(Para.of(name, "h2"))
        if rows:
            width = max(len(r) for r in rows)
            doc.add(Table([[Cell([Para.of(r[c] if c < len(r) else "")], ri == 0 and len(rows) > 1)
                            for c in range(width)] for ri, r in enumerate(rows)]))
    return doc
