import io
import tempfile
import zipfile

import pytest
from docx import Document
from fastapi import HTTPException, UploadFile
from reportlab.pdfgen import canvas
from starlette.requests import Request

from src.parser.classifier import classify, extract_skills
from src.parser.extractor import extract_text
from src.parser.forms import read_form


def pdf_bytes(text="Python Aerospace Engineering SolidWorks"):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(40, 750, text)
    pdf.save()
    return buffer.getvalue()


def docx_bytes():
    buffer = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Bachelor of Computer Science. Expected graduation May 2028.")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Python SQL"
    doc.save(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("filename,payload,expected", [("resume.pdf", pdf_bytes(), "SolidWorks"), ("resume.docx", docx_bytes(), "Python SQL")], ids=["pdf", "docx"])
async def test_in_memory_extraction(filename, payload, expected, monkeypatch):
    def no_disk(*args, **kwargs):
        raise AssertionError("Resume processing must not use a temporary file")
    monkeypatch.setattr(tempfile, "TemporaryFile", no_disk)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", no_disk)
    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", no_disk)
    upload = UploadFile(file=io.BytesIO(payload), filename=filename)
    assert expected in await extract_text(upload)
    assert upload.file.closed


async def test_multipart_large_file_never_spools(monkeypatch):
    import starlette.formparsers
    def no_disk(*args, **kwargs):
        raise AssertionError("Spooling is forbidden")
    monkeypatch.setattr(starlette.formparsers, "SpooledTemporaryFile", no_disk)
    payload = b"%PDF-" + b"x" * (2 * 1024 * 1024)
    body = b'--test\r\nContent-Disposition: form-data; name="file"; filename="large.pdf"\r\nContent-Type: application/pdf\r\n\r\n' + payload + b'\r\n--test--\r\n'
    sent = False
    async def receive():
        nonlocal sent
        assert not sent
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}
    request = Request({"type": "http", "headers": [(b"content-type", b"multipart/form-data; boundary=test")]}, receive)
    fields, upload = await read_form(request)
    assert isinstance(upload.file, io.BytesIO)
    assert await upload.read() == payload
    await upload.close()


@pytest.mark.parametrize("filename,payload,status", [("bad.pdf", b"not pdf", 422), ("bad.docx", b"not zip", 422), ("bad.exe", b"xyz", 415), ("empty.pdf", b"", 422), ("huge.pdf", b"x" * (8 * 1024 * 1024 + 1), 413)], ids=["corrupt-pdf", "corrupt-docx", "unsupported", "empty", "oversized"])
async def test_invalid_uploads_closed(filename, payload, status):
    upload = UploadFile(file=io.BytesIO(payload), filename=filename)
    with pytest.raises(HTTPException) as exc:
        await extract_text(upload)
    assert exc.value.status_code == status
    assert upload.file.closed


async def test_docx_decompression_limit():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("large.xml", b"x" * (33 * 1024 * 1024))
    buffer.seek(0)
    with pytest.raises(HTTPException):
        await extract_text(UploadFile(file=buffer, filename="bomb.docx"))


def test_profile_and_keyword_boundaries():
    profile = classify("Bachelor of Aerospace Engineering\nGraduation May 2028\nHartford, CT\nSolidWorks MATLAB propulsion Python")
    assert profile.fields[0] == "aerospace"
    assert profile.location == "CT"
    assert profile.graduation_year == 2028
    assert profile.degree_level == "Bachelor's"
    assert "solidworks" in profile.skills
    assert "java" not in extract_skills("JavaScript")
    assert "c" not in extract_skills("C++ C#")
    assert "r" not in extract_skills("research")
    assert classify("I work IN research OR software").location is None


def test_overrides_and_no_invented_skills():
    profile = classify("Python", "aerospace", "Connecticut")
    assert profile.fields[0] == "aerospace"
    assert profile.skills == ["python"]
    assert profile.location == "CT"
    assert classify("", "finance").skills == []
