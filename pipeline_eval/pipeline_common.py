"""
Shared orchestration for the full-pipeline evaluation and the live demo
(thesis S4.2.4 / sec:pipeline-eval): text/voice input -> STT (if voice) ->
router -> VLM (only for intent="vlm_query") -> response text -> TTS.

This module does not reimplement any stage. It imports the exact functions
already used by the three per-component harnesses, so a pipeline run and a
per-component run are, stage for stage, running identical code:

  router_eval/router_common.py  -> call_router, load_semantic_map, normalize_destination
  router_eval/eval_router.py    -> grade_item
  vlm_eval/eval_moondream.py    -> query_moondream, grade_open, grade_presence
  speech_eval/tts_common.py     -> synthesize
  speech_eval/stt_common.py     -> transcribe
  speech_eval/wer.py            -> word_error_rate

Response wording for non-vlm_query intents (navigate/stop/chat/unknown) is
an evaluation-harness stand-in, not a literal transcript of production
output: in the real system, "arrived"/"path blocked" style announcements
come from Nav2 goal feedback and chat replies come from the same Qwen2.5
model in freeform mode (final_book/chapters/ch3_design_implementation.tex,
S3.4.3/S7.3), neither of which this harness re-implements. The wording here
only exists to (a) prove every branch produces both a text and a spoken
response, and (b) give demo.py something concrete to say out loud.
"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent
REPO_ROOT = ROOT.parent

for _dir_name in ("router_eval", "vlm_eval", "speech_eval"):
    _path = str(REPO_ROOT / _dir_name)
    if _path not in sys.path:
        sys.path.insert(0, _path)

from router_common import call_router, load_semantic_map, normalize_destination  # noqa: E402
from eval_router import grade_item  # noqa: E402
from eval_moondream import query_moondream, grade_open, grade_presence  # noqa: E402
from tts_common import synthesize  # noqa: E402
from stt_common import transcribe  # noqa: E402
from wer import word_error_rate  # noqa: E402

IMAGES_DIR = REPO_ROOT / "vlm_eval" / "images"
SEMANTIC_MAP_PATH = REPO_ROOT / "router_eval" / "semantic_map.yaml"

DEFAULT_HOST = "http://localhost:11434"
DEFAULT_ROUTER_MODEL = "qwen2.5:1.5b-instruct"
DEFAULT_VLM_MODEL = "moondream"
VLM_TIMEOUT_S = 8.0


def synthesize_response_text(parsed, vlm_answer=None, semantic_map=None):
    """Turn a router decision (+ VLM answer, if any) into the wheelchair's
    spoken/written reply. Harness stand-in wording - see module docstring."""
    if parsed is None:
        return "Sorry, I didn't catch that. Could you say it again?"

    intent = parsed.get("intent")
    destination = parsed.get("destination")

    if intent == "navigate":
        known = semantic_map if semantic_map is not None else load_semantic_map()
        known_norm = {normalize_destination(k) for k in known.keys()}
        if normalize_destination(destination) in known_norm:
            return f"Navigating to the {destination.replace('_', ' ')}."
        return "I don't know that location. Could you name a room I already know?"

    if intent == "stop":
        return "Stopping now."

    if intent == "vlm_query":
        if vlm_answer:
            return vlm_answer
        return "I couldn't get a look at that just now."

    if intent == "teach_location":
        if destination:
            return f"Got it, I've saved this spot as {destination.replace('_', ' ')}."
        return "Okay, what would you like to call this spot?"

    # chat / unknown
    return "Could you clarify what you'd like me to do?"


def run_pipeline_item(item, host=DEFAULT_HOST, router_model=DEFAULT_ROUTER_MODEL,
                       vlm_model=DEFAULT_VLM_MODEL, audio_dir=None, tag=""):
    """Runs one test_set.json item through the full round trip.

    item fields expected: id, category, utterance (ground-truth text),
    plus either router-grading fields (expected_intent/expected_destination/
    grading_rule) or VLM-grading fields (image/type/accept_keywords or
    expected+is_hallucination_probe), or both.

    Returns a flat dict with every stage's output + timing, suitable for
    direct json.dumps into results/transcript.json.
    """
    utterance = item["utterance"]
    audio_dir = Path(audio_dir) if audio_dir else (ROOT / "results" / "audio")
    audio_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{tag}{item.get('id', 'item')}"

    # 1. TTS the ground-truth utterance to fabricate "spoken" input (same
    #    accepted stand-in speech_eval already uses - no real recordings).
    input_wav = audio_dir / f"{stem}_input.wav"
    tts_in_elapsed, tts_in_duration = synthesize(utterance, input_wav)

    # 2. STT it back -> what the real system would actually receive.
    recognized_text, stt_elapsed = transcribe(input_wav)
    input_wer = word_error_rate(utterance, recognized_text)

    # 3. Route the recognized text (what the real system sees)...
    parsed, raw_response, router_elapsed, router_error = call_router(
        host, router_model, recognized_text
    )
    # ...and also the ground-truth text, purely to isolate STT-induced
    # routing changes from router errors proper (cascading-error metric).
    parsed_gt, _raw_gt, _elapsed_gt, error_gt = call_router(
        host, router_model, utterance
    )
    cascading_error = (parsed != parsed_gt) if (error_gt is None and router_error is None) else None

    grading = {}
    if "grading_rule" in item:
        grading = grade_item(item, parsed, router_error)

    # 4. VLM, only if the recognized-text routing resolved to vlm_query.
    vlm_answer = None
    vlm_elapsed = None
    vlm_timed_out = None
    vlm_error = None
    vlm_correct = None
    vlm_hallucinated = None
    if parsed and parsed.get("intent") == "vlm_query" and "image" in item:
        image_path = IMAGES_DIR / item["image"]
        query_text = parsed.get("query") or recognized_text
        vlm_answer, vlm_elapsed, vlm_timed_out, vlm_error = query_moondream(
            host, vlm_model, image_path, query_text, VLM_TIMEOUT_S, None
        )
        if not vlm_error:
            if item.get("type") == "open":
                vlm_correct = grade_open(vlm_answer, item["accept_keywords"])
            elif item.get("type") == "presence":
                vlm_correct = grade_presence(vlm_answer, item["expected"])
                if item.get("is_hallucination_probe"):
                    vlm_hallucinated = grade_presence(vlm_answer, "yes")

    # 5. Build the final response text.
    response_text = synthesize_response_text(parsed, vlm_answer)

    # 6. TTS the response text -> the spoken half of "voice and text both".
    response_wav = audio_dir / f"{stem}_response.wav"
    tts_out_elapsed, tts_out_duration = synthesize(response_text, response_wav)

    total_latency = stt_elapsed + router_elapsed + (vlm_elapsed or 0.0) + tts_out_elapsed

    return {
        "id": item.get("id"),
        "category": item.get("category"),
        "utterance": utterance,
        "input_wav": str(input_wav),
        "recognized_text": recognized_text,
        "input_wer": input_wer,
        "tts_in_latency_s": round(tts_in_elapsed, 3),
        "tts_in_duration_s": round(tts_in_duration, 3),
        "stt_latency_s": round(stt_elapsed, 3),
        "router_latency_s": round(router_elapsed, 3),
        "router_raw_response": raw_response,
        "parsed_intent": parsed.get("intent") if parsed else None,
        "parsed_destination": parsed.get("destination") if parsed else None,
        "parsed_query": parsed.get("query") if parsed else None,
        "router_error": router_error,
        "ground_truth_parsed_intent": parsed_gt.get("intent") if parsed_gt else None,
        "ground_truth_parsed_destination": parsed_gt.get("destination") if parsed_gt else None,
        "cascading_error": cascading_error,
        **grading,
        "vlm_answer": vlm_answer,
        "vlm_latency_s": round(vlm_elapsed, 3) if vlm_elapsed is not None else None,
        "vlm_timed_out": vlm_timed_out,
        "vlm_error": vlm_error,
        "vlm_correct": vlm_correct,
        "vlm_hallucinated": vlm_hallucinated,
        "response_text": response_text,
        "response_wav": str(response_wav),
        "tts_out_latency_s": round(tts_out_elapsed, 3),
        "tts_out_duration_s": round(tts_out_duration, 3),
        "total_latency_s": round(total_latency, 3),
    }
