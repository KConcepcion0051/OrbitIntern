"""Bounded memory-only multipart ingestion; bypasses Starlette's disk spooling."""
from email import policy
from email.parser import BytesParser
from io import BytesIO
from urllib.parse import parse_qs

from fastapi import HTTPException, Request, UploadFile

from src.config import MAX_REQUEST


async def read_form(request: Request) -> tuple[dict[str, str], UploadFile | None]:
    content_type = request.headers.get("content-type", "")
    if "\r" in content_type or "\n" in content_type:
        raise HTTPException(400, "Invalid content type.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_REQUEST:
            raise HTTPException(413, "Request too large. Resume limit is 8 MB.")
        body.extend(chunk)
    fields, upload = {}, None
    try:
        if content_type.startswith("application/x-www-form-urlencoded"):
            fields = {key: values[-1] for key, values in parse_qs(body.decode("utf-8"), max_num_fields=20).items()}
        elif content_type.startswith("multipart/form-data"):
            message = BytesParser(policy=policy.default).parsebytes(
                b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + bytes(body)
            )
            if not message.is_multipart() or message.defects:
                raise ValueError("Invalid multipart")
            parts = list(message.iter_parts())
            if len(parts) > 20:
                raise ValueError("Too many fields")
            for part in parts:
                name = part.get_param("name", header="content-disposition")
                payload = part.get_payload(decode=True)
                if part.is_multipart() or part.defects or payload is None:
                    raise ValueError("Invalid part")
                filename = part.get_filename()
                if filename:
                    if name != "file" or upload is not None:
                        raise ValueError("Only one file supported")
                    upload = UploadFile(file=BytesIO(payload), filename=filename, size=len(payload))
                elif name:
                    if len(payload) > 20000:
                        raise ValueError("Field too long")
                    fields[name] = payload.decode("utf-8")
        else:
            raise HTTPException(415, "Use multipart/form-data or application/x-www-form-urlencoded.")
        if any(len(value) > 20000 for value in fields.values()):
            raise ValueError("Field too long")
        return fields, upload
    except (ValueError, UnicodeError) as exc:
        if upload:
            await upload.close()
        raise HTTPException(400, "Invalid form or oversized text field.") from exc
    finally:
        body.clear()
