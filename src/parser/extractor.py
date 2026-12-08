"""Document readers receive streams only; never filenames or temporary files."""
import io
import zipfile
from pathlib import PurePath

import pdfplumber
from docx import Document
from fastapi import HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from src.config import MAX_UPLOAD


def extract_bytes(buffer: io.BytesIO, extension: str) -> str:
    try:
        if extension == ".pdf":
            if buffer.read(5) != b"%PDF-":
                raise ValueError("Invalid PDF")
            buffer.seek(0)
            with pdfplumber.open(buffer) as document:
                if len(document.pages) > 100:
                    raise ValueError("Too many pages")
                text = "\n".join(page.extract_text() or "" for page in document.pages)
        else:
            with zipfile.ZipFile(buffer) as archive:
                if sum(item.file_size for item in archive.infolist()) > 32 * 1024 * 1024:
                    raise ValueError("Expanded document too large")
                if len(archive.infolist()) > 2000:
                    raise ValueError("Too many document entries")
            buffer.seek(0)
            document = Document(buffer)
            parts = [p.text for p in document.paragraphs]
            parts.extend(cell.text for table in document.tables for row in table.rows for cell in row.cells)
            text = "\n".join(parts)
    except Exception as exc:
        raise HTTPException(422, "Cannot read this document. Use an unencrypted PDF (up to 100 pages) or a valid DOCX.") from exc
    if not text.strip():
        raise HTTPException(422, "No readable text found. Use a text-based PDF, DOCX, or the manual profile.")
    if len(text) > 200_000:
        raise HTTPException(422, "The document contains too much text. Please use a shorter resume.")
    return text


async def extract_text(upload: UploadFile) -> str:
    buffer = io.BytesIO()
    try:
        extension = PurePath(upload.filename or "").suffix.lower()
        if extension not in {".pdf", ".docx"}:
            raise HTTPException(415, "Upload a PDF or DOCX file.")
        while chunk := await upload.read(64 * 1024):
            if buffer.tell() + len(chunk) > MAX_UPLOAD:
                raise HTTPException(413, "Resume must be 8 MB or smaller.")
            buffer.write(chunk)
        if not buffer.tell():
            raise HTTPException(422, "The uploaded file is empty.")
        buffer.seek(0)
        return await run_in_threadpool(extract_bytes, buffer, extension)
    finally:
        buffer.close()
        await upload.close()
