"""Readable CSV and Excel exports, built in memory from the listings the browser sends back.

One column definition drives both formats, so a CSV opened in any spreadsheet
and the formatted .xlsx always agree.
"""
import csv
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MAX_ROWS = 20_000
MAX_TEXT = 2_000
TIER_LABELS = {"strong": "Strong", "promising": "Promising", "explore": "Explore"}
TIER_FILLS = {"Strong": "DCEBD3", "Promising": "F8EBD0", "Explore": "EEEEEA"}
SCORE_NOTE = ("Match % = 40 skill evidence + 35 role relevance + 10 location + 10 degree level + 5 timing, "
              "minus penalties for likely dealbreakers. A guide to where to look first, not a prediction of hiring.")


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        items = [item.get("text", "") if isinstance(item, dict) else item for item in value]
        return ", ".join(str(item) for item in items if item not in (None, ""))[:MAX_TEXT]
    return str(value)[:MAX_TEXT]


def _date(value):
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _all_locations(role):
    places = role.get("locations") or []
    return "; ".join(str(place) for place in places)[:MAX_TEXT] if isinstance(places, list) and len(places) > 1 else ""


# (header, width, wrap, getter)
COLUMNS = [
    ("Match %", 9, False, lambda r: int(r["score"]) if isinstance(r.get("score"), (int, float)) else None),
    ("Fit", 11, False, lambda r: TIER_LABELS.get(r.get("tier"), "")),
    ("Role", 46, True, lambda r: _text(r.get("title"))),
    ("Company", 24, True, lambda r: _text(r.get("company"))),
    ("Location", 24, True, lambda r: _text(r.get("location"))),
    ("All locations", 32, True, _all_locations),
    ("Work mode", 12, False, lambda r: "Not listed" if r.get("work_mode") in (None, "", "Unspecified") else _text(r.get("work_mode"))),
    ("Term", 16, True, lambda r: _text(r.get("terms"))),
    ("Degree", 20, True, lambda r: _text(r.get("degrees"))),
    ("Deadline", 13, False, lambda r: _date(r.get("deadline"))),
    ("Posted", 13, False, lambda r: _date(r.get("posted_at"))),
    ("Pay", 22, True, lambda r: _text(r.get("salary"))),
    ("Skills you have", 30, True, lambda r: _text(r.get("matched_keywords"))),
    ("Skills to build", 30, True, lambda r: _text(r.get("missing_skills"))),
    ("Notes", 36, True, lambda r: _text(r.get("fit_notes"))),
    ("Verified open", 10, False, lambda r: "Yes" if r.get("verified_open") is True else ""),
    ("Evidence", 15, False, lambda r: "Full description" if r.get("match_evidence") == "title_and_description" else "Title only"),
    ("Source", 22, True, lambda r: _text(r.get("source_name"))),
    ("Apply link", 14, False, lambda r: _text(r.get("url")) if str(r.get("url", "")).startswith(("https://", "http://")) else ""),
]


def table(roles: list) -> tuple[list[str], list[list]]:
    if not isinstance(roles, list) or len(roles) > MAX_ROWS:
        raise ValueError("Export a list of at most 20,000 listings.")
    rows = [[getter(role) for *_, getter in COLUMNS] for role in roles if isinstance(role, dict)]
    return [header for header, *_ in COLUMNS], rows


def _safe(value: str) -> str:
    # Spreadsheet apps run cells that start with these characters as formulas.
    return "'" + value if value[:1] in {"=", "+", "-", "@", "\t", "\r"} else value


def to_csv(roles: list) -> bytes:
    headers, rows = table(roles)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if value is None else _safe(value.isoformat() if isinstance(value, date) else str(value)) for value in row])
    return ("﻿" + buffer.getvalue()).encode("utf-8")


def to_xlsx(roles: list, sample: bool = False) -> bytes:
    headers, rows = table(roles)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sample results" if sample else "Internships"
    sheet.append(headers)
    header_font, header_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="557348")
    for cell in sheet[1]:
        cell.font, cell.fill = header_font, header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    link_column = headers.index("Apply link")
    for row in rows:
        cells = []
        for value in row:
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("", value)
            cells.append(value)
        sheet.append(cells)
        excel_row = sheet.max_row
        for index, value in enumerate(cells):
            cell = sheet.cell(excel_row, index + 1)
            if isinstance(value, str):
                cell.data_type = "s"  # Never let listing text become a formula.
            if isinstance(value, date):
                cell.number_format = "mmm d, yyyy"
        url = cells[link_column]
        if url:
            cell = sheet.cell(excel_row, link_column + 1)
            cell.value, cell.hyperlink = "Apply ↗", url
            cell.font = Font(color="1F5FBF", underline="single")
        tier = cells[1]
        if tier in TIER_FILLS:
            fill = PatternFill("solid", fgColor=TIER_FILLS[tier])
            sheet.cell(excel_row, 1).fill = sheet.cell(excel_row, 2).fill = fill
            sheet.cell(excel_row, 1).font = Font(bold=True)
    for index, (header, width, wrap, _) in enumerate(COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
        for (cell,) in sheet.iter_rows(min_row=2, min_col=index, max_col=index):
            cell.alignment = Alignment(vertical="top", wrap_text=wrap)
    sheet.freeze_panes = "D2"  # Keep the header, match, fit, and role visible while scrolling.
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, sheet.max_row)}"
    sheet.row_dimensions[1].height = 30

    about = workbook.create_sheet("About")
    lines = [
        ("OrbitIntern results", Font(bold=True, size=14)),
        (f"Exported {date.today():%B} {date.today().day}, {date.today().year} · {len(rows)} listings", None),
        ("Sample data: these listings are fictional." if sample else "Live public listings, filtered as shown in the app when exported.", None),
        ("", None),
        (SCORE_NOTE, None),
        ("Fit: Strong 75+, Promising 55-74, Explore below 55.", None),
        ("Evidence: 'Title only' means the feed gave no description, so skill evidence is neutral; open the posting to check requirements.", None),
        ("Verified open: read live from the employer's or agency's own job board during the scan.", None),
    ]
    for text, font in lines:
        about.append([text])
        if font:
            about.cell(about.max_row, 1).font = font
        about.cell(about.max_row, 1).alignment = Alignment(wrap_text=True, vertical="top")
    about.column_dimensions["A"].width = 110

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
