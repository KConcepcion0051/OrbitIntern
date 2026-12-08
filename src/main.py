import json
from contextlib import aclosing, asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.config import FIELDS, ROOT
from src.correlator.engine import correlate
from src.fetcher.client import scan_events
from src.fetcher.sample import SAMPLE_PROFILE, sample_sources
from src.parser.classifier import classify
from src.parser.extractor import extract_text
from src.parser.forms import read_form


@asynccontextmanager
async def lifespan(app):
    app.state.active_scans = 0
    yield


app = FastAPI(title="OrbitIntern", version="1.0.0", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"])


@app.middleware("http")
async def privacy_headers(request: Request, call_next):
    # Reject browser cross-origin submissions, including multipart simple requests.
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "Cross-origin requests are not accepted."}, status_code=403)
    response = await call_next(request)
    response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; form-action 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"})
    return response


@app.get("/api/health")
async def health():
    return {"status": "ok", "retention": "memory-only", "llm": False}


@app.get("/api/fields")
async def fields():
    return [{"id": key, "label": value["label"]} for key, value in FIELDS.items()]


@app.post("/api/scan")
async def scan(request: Request):
    # One active scan keeps memory and provider request rates bounded locally.
    if getattr(app.state, "active_scans", 0):
        raise HTTPException(429, "A scan is already running. Wait for it to finish or cancel it.")
    app.state.active_scans = 1
    try:
        form, upload = await read_form(request)
        try:
            mode = form.get("mode", "live")
            if mode not in {"live", "sample"}:
                raise HTTPException(422, "Choose a live or sample scan.")
            field = form.get("field", "")
            if field and field not in FIELDS:
                raise HTTPException(422, "Choose a recognized field.")
            text = form.get("text", "").strip()
            if upload:
                text = (await extract_text(upload)) + "\n" + text
            if mode == "sample" and not text and not field:
                text = SAMPLE_PROFILE
            if not text and not field:
                raise HTTPException(422, "Add a resume, enter your skills, or choose a field.")
            profile = classify(text, field, form.get("location", ""))
            del text
            form.clear()
            sources, leaders = (sample_sources(), []) if mode == "sample" else correlate(profile)
        finally:
            if upload:
                await upload.close()
    except BaseException:
        app.state.active_scans = 0
        raise

    async def stream():
        try:
            yield encode({"event": "profile", "profile": profile.model_dump(), "sources": [source.model_dump() for source in sources], "leaders": leaders})
            events = scan_events(profile, sources, leaders, sample=True) if mode == "sample" else scan_events(profile, sources, leaders)
            async with aclosing(events) as events:
                async for event in events:
                    if await request.is_disconnected():
                        break
                    yield encode(event)
        except Exception:
            yield encode({"event": "error", "message": "The scan stopped unexpectedly. You can retry; no profile is saved."})
        finally:
            app.state.active_scans = 0

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def encode(event):
    return f"event: {event['event']}\ndata: {json.dumps(event, ensure_ascii=True)}\n\n"


@app.get("/")
async def index():
    return FileResponse(ROOT / "src" / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "src" / "static"), name="static")
