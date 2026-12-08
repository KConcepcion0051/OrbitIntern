import csv
import io
from datetime import date

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from src.export import to_csv, to_xlsx
from src.main import app

ROLE = {"score": 82, "tier": "strong", "title": "Software Engineer Intern", "company": "Acme", "location": "Hartford, CT +1 more",
        "locations": ["Hartford, CT", "Remote in USA"], "work_mode": "Unspecified", "terms": ["Summer 2027"],
        "degrees": ["Bachelor's", "Master's"], "deadline": "2027-01-15", "posted_at": "2026-11-30", "salary": "$30/hr",
        "matched_keywords": ["python", "sql"], "missing_skills": ["docker"],
        "fit_notes": [{"tone": "good", "text": "In CT"}, {"tone": "good", "text": "Software / IT role"}],
        "verified_open": True, "match_evidence": "title_and_description", "source_name": "Acme", "url": "https://jobs.example/1"}
HOSTILE = {**ROLE, "title": "=HYPERLINK(\"http://evil\")", "company": "+cmd", "url": "javascript:alert(1)", "tier": "explore",
           "verified_open": False, "match_evidence": "title_only", "locations": ["NYC"]}


def test_csv_is_readable_and_formula_safe():
    rows = list(csv.reader(io.StringIO(to_csv([ROLE, HOSTILE]).decode("utf-8-sig"))))
    header = rows[0]
    assert header[:5] == ["Match %", "Fit", "Role", "Company", "Location"]
    record = dict(zip(header, rows[1]))
    assert record["Fit"] == "Strong" and record["Work mode"] == "Not listed"
    assert record["All locations"] == "Hartford, CT; Remote in USA"
    assert record["Skills you have"] == "python, sql" and record["Notes"] == "In CT, Software / IT role"
    assert record["Verified open"] == "Yes" and record["Evidence"] == "Full description"
    assert record["Deadline"] == "2027-01-15"
    hostile = dict(zip(header, rows[2]))
    assert hostile["Role"].startswith("'=") and hostile["Company"] == "'+cmd"
    assert hostile["Apply link"] == "" and hostile["Evidence"] == "Title only" and hostile["All locations"] == ""
    assert "match_evidence" not in header and "is_sample" not in header


def test_xlsx_is_formatted_and_never_contains_formulas():
    book = load_workbook(io.BytesIO(to_xlsx([ROLE, HOSTILE], sample=True)))
    sheet = book["Sample results"]
    assert sheet.freeze_panes == "D2" and sheet.auto_filter.ref == "A1:S3"
    assert sheet["A1"].value == "Match %" and sheet["A1"].font.bold
    assert sheet["A2"].value == 82 and sheet["J2"].value.date() == date(2027, 1, 15)
    assert sheet["S2"].value == "Apply ↗" and sheet["S2"].hyperlink.target == "https://jobs.example/1"
    assert sheet["S3"].hyperlink is None
    assert sheet["C3"].data_type == "s" and sheet["C3"].value.startswith("=")
    assert sheet.column_dimensions["C"].width > 40
    assert "fictional" in " ".join(str(cell.value) for cell in book["About"]["A"])


def test_export_endpoint():
    with TestClient(app) as client:
        response = client.post("/api/export", json={"format": "xlsx", "roles": [ROLE]})
        assert response.status_code == 200
        assert response.headers["content-disposition"] == 'attachment; filename="orbitintern-results.xlsx"'
        assert response.headers["cache-control"] == "no-store"
        assert load_workbook(io.BytesIO(response.content))["Internships"]["C2"].value == "Software Engineer Intern"
        csv_response = client.post("/api/export", json={"format": "csv", "sample": True, "roles": [ROLE]})
        assert csv_response.text.lstrip("﻿").startswith("Match %,Fit,Role")
        assert 'orbitintern-sample.csv' in csv_response.headers["content-disposition"]
        assert client.post("/api/export", json={"format": "exe", "roles": []}).status_code == 422
        assert client.post("/api/export", json={"format": "csv", "roles": "nope"}).status_code == 422
        assert client.post("/api/export", content=b"x", headers={"Content-Type": "text/plain"}).status_code == 415
        assert client.post("/api/export", json={"format": "csv", "roles": []},
                           headers={"Origin": "https://elsewhere.example"}).status_code == 403
