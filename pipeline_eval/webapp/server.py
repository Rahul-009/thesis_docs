"""
FastAPI backend for the pipeline web interface: a browser-based UI over the
same full round trip demo.py drives from the CLI (text/voice input -> STT ->
router -> VLM -> response as text + speech). Reuses pipeline_common.py's
functions directly - no pipeline logic lives here, only HTTP plumbing.

This backend is a stand-in for the real ROS2 nodes described in
final_book/chapters/ch3_design_implementation.tex (Modern Tools list names
"React with roslibjs over a ROS2 web-bridge websocket" for the companion
tablet/touchscreen interface, reused from the published baseline). The
frontend (static/app.js) funnels every turn through one sendTurn()
function precisely so that a future swap to a rosbridge websocket only
touches that one function.

Usage (from pipeline_eval\\, using this dir's own venv):
    venv\\Scripts\\python -m uvicorn webapp.server:app --host 127.0.0.1 --port 8000
Then open http://localhost:8000 in a browser.
"""

import sys
import uuid
from pathlib import Path

from fastapi import FastAPI, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

WEBAPP_ROOT = Path(__file__).parent
sys.path.insert(0, str(WEBAPP_ROOT.parent))

from pipeline_common import (  # noqa: E402
    DEFAULT_HOST,
    DEFAULT_ROUTER_MODEL,
    DEFAULT_VLM_MODEL,
    IMAGES_DIR,
    VLM_TIMEOUT_S,
    call_router,
    query_moondream,
    synthesize,
    synthesize_response_text,
    transcribe,
)

AUDIO_DIR = WEBAPP_ROOT.parent / "results" / "webapp" / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Autonomous Wheelchair - Pipeline Demo")
app.mount("/static", StaticFiles(directory=WEBAPP_ROOT / "static"), name="static")
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")
app.mount("/audio", StaticFiles(directory=AUDIO_DIR), name="audio")


@app.get("/")
def index():
    return FileResponse(WEBAPP_ROOT / "static" / "index.html")


@app.get("/api/images")
def list_images():
    names = sorted(p.name for p in IMAGES_DIR.glob("*.jpg")) + sorted(p.name for p in IMAGES_DIR.glob("*.png"))
    return {"images": names, "default": "kitchen.jpg" if "kitchen.jpg" in names else (names[0] if names else None)}


def _round(x):
    return round(x, 3) if isinstance(x, (int, float)) else x


@app.post("/api/turn")
def turn(
    mode: str = Form(...),
    text: str = Form(None),
    image: str = Form("kitchen.jpg"),
    audio: UploadFile = None,
):
    turn_id = uuid.uuid4().hex[:12]
    result = {
        "input_mode": mode,
        "recognized_text": None,
        "stt_latency_s": None,
        "router": None,
        "router_latency_s": None,
        "vlm_answer": None,
        "vlm_latency_s": None,
        "response_text": None,
        "response_audio_url": None,
        "tts_latency_s": None,
        "total_latency_s": None,
        "error": None,
    }
    total = 0.0

    # --- Stage: get input text -----------------------------------------
    if mode == "voice":
        if audio is None:
            result["error"] = "No audio uploaded for voice mode."
            return JSONResponse(result, status_code=400)
        suffix = Path(audio.filename or "input.webm").suffix or ".webm"
        input_path = AUDIO_DIR / f"{turn_id}_input{suffix}"
        input_path.write_bytes(audio.file.read())
        try:
            recognized_text, stt_elapsed = transcribe(input_path)
        except Exception as e:  # noqa: BLE001 - surfaced to the frontend, not fatal
            result["error"] = f"STT failed: {e}"
            return JSONResponse(result, status_code=502)
        result["recognized_text"] = recognized_text
        result["stt_latency_s"] = _round(stt_elapsed)
        total += stt_elapsed
        input_text = recognized_text
    elif mode == "text":
        if not text or not text.strip():
            result["error"] = "No text provided for text mode."
            return JSONResponse(result, status_code=400)
        input_text = text.strip()
    else:
        result["error"] = f"Unknown mode: {mode!r} (expected 'text' or 'voice')."
        return JSONResponse(result, status_code=400)

    # --- Stage: router -----------------------------------------------------
    parsed, raw, router_elapsed, router_error = call_router(DEFAULT_HOST, DEFAULT_ROUTER_MODEL, input_text)
    result["router_latency_s"] = _round(router_elapsed)
    total += router_elapsed
    if router_error:
        result["error"] = f"Router error: {router_error}"
        result["router"] = {"raw": raw, "error": router_error}
        return JSONResponse(result, status_code=502)
    result["router"] = {
        "intent": parsed["intent"],
        "destination": parsed.get("destination"),
        "query": parsed.get("query"),
        "raw": raw,
    }

    # --- Stage: VLM (only if routed to vlm_query) ---------------------------
    vlm_answer = None
    if parsed.get("intent") == "vlm_query":
        image_path = IMAGES_DIR / image
        if not image_path.exists():
            result["error"] = f"Selected image not found: {image!r}"
            return JSONResponse(result, status_code=400)
        query_text = parsed.get("query") or input_text
        vlm_answer, vlm_elapsed, timed_out, vlm_error = query_moondream(
            DEFAULT_HOST, DEFAULT_VLM_MODEL, image_path, query_text, VLM_TIMEOUT_S, None
        )
        result["vlm_latency_s"] = _round(vlm_elapsed)
        total += vlm_elapsed
        if vlm_error:
            result["error"] = f"VLM error: {vlm_error}"
            return JSONResponse(result, status_code=502)
        result["vlm_answer"] = vlm_answer
        if timed_out:
            result["vlm_timed_out"] = True

    # --- Stage: response text + TTS -----------------------------------------
    response_text = synthesize_response_text(parsed, vlm_answer)
    response_path = AUDIO_DIR / f"{turn_id}_response.wav"
    tts_elapsed, _duration = synthesize(response_text, response_path)
    total += tts_elapsed

    result["response_text"] = response_text
    result["response_audio_url"] = f"/audio/{response_path.name}"
    result["tts_latency_s"] = _round(tts_elapsed)
    result["total_latency_s"] = _round(total)

    return JSONResponse(result)
