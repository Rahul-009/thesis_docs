"""
Live single-turn demonstration of the full pipeline: user input (voice or
text) -> STT (if voice) -> router -> VLM (only for intent="vlm_query") ->
response, emitted as both text and synthesized speech.

Uses the exact same stage functions as eval_pipeline.py (imported via
pipeline_common, which itself imports them unmodified from router_eval/
vlm_eval/speech_eval) - this is not a separate reimplementation of the
pipeline, just a single-shot, printed-and-played driver over the same code.

Usage (from pipeline_eval\\, using this dir's own venv):
    venv\\Scripts\\python demo.py --text "What's on the kitchen table?" --image ..\\vlm_eval\\images\\kitchen.jpg
    venv\\Scripts\\python demo.py --text "take me to the bedroom"
    venv\\Scripts\\python demo.py --text "stop" --simulate-voice
    venv\\Scripts\\python demo.py --voice path\\to\\recording.wav --image ..\\vlm_eval\\images\\bedroom.jpg

--simulate-voice: synthesizes --text to a WAV first (standing in for a real
spoken command, same accepted fabrication used throughout this thesis's
speech evaluation - see speech_eval/README.md), then transcribes it back,
so the voice-input path can be shown end-to-end without a microphone.
--voice: transcribes an existing WAV file directly (a real recording, if
you have one).
Exactly one of --text (without --simulate-voice), --voice, or
--text --simulate-voice must be given.

--image: always loaded (mirrors the real VLM node's one-slot "always have
the latest camera frame ready" buffer, Ch.3 S3.4.3) but only queried if the
routed intent turns out to be vlm_query. Defaults to
vlm_eval/images/kitchen.jpg.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from pipeline_common import (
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

ROOT = Path(__file__).parent
DEMO_DIR = ROOT / "results" / "demo"


def play_wav(path):
    try:
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME)
    except Exception as e:  # noqa: BLE001 - playback is best-effort, never fatal
        print(f"  (could not auto-play audio: {e}; file is saved at {path})")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--text", help="Text input (used directly, or synthesized first with --simulate-voice).")
    parser.add_argument("--voice", help="Path to an existing WAV file to transcribe as the input.")
    parser.add_argument("--simulate-voice", action="store_true",
                         help="With --text: synthesize it to a WAV then transcribe it back, to demonstrate the voice-input path without a microphone.")
    parser.add_argument("--image", default=str(IMAGES_DIR / "kitchen.jpg"),
                         help="Camera-frame stand-in image, queried only if intent=vlm_query.")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--router-model", default=DEFAULT_ROUTER_MODEL)
    parser.add_argument("--vlm-model", default=DEFAULT_VLM_MODEL)
    parser.add_argument("--play", dest="play", action="store_true", default=True)
    parser.add_argument("--no-play", dest="play", action="store_false")
    args = parser.parse_args()

    if not args.voice and not args.text:
        parser.error("provide --text and/or --voice (see --help)")
    if args.voice and args.text and not args.simulate_voice:
        parser.error("--voice and --text are alternatives; use --simulate-voice if you want --text turned into audio first")

    run_dir = DEMO_DIR / time.strftime("%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    trace = {}
    step = 1

    print("=" * 70)
    print("Full-pipeline live demo: input -> STT -> router -> VLM -> response")
    print("=" * 70)

    # --- Stage: get input text -----------------------------------------
    if args.voice:
        voice_path = Path(args.voice)
        print(f"[{step}] Input: voice file {voice_path}")
        recognized_text, stt_elapsed = transcribe(voice_path)
        print(f"    STT ({stt_elapsed:.2f}s) -> {recognized_text!r}")
        trace["input_mode"] = "voice_file"
        trace["stt_latency_s"] = round(stt_elapsed, 3)
        input_text = recognized_text
        step += 1
    elif args.simulate_voice:
        print(f"[{step}] Input (text, to be simulated as spoken): {args.text!r}")
        input_wav = run_dir / "input.wav"
        tts_elapsed, duration = synthesize(args.text, input_wav)
        print(f"    TTS ({tts_elapsed:.2f}s, {duration:.2f}s audio) -> {input_wav}")
        step += 1
        recognized_text, stt_elapsed = transcribe(input_wav)
        print(f"[{step}] STT ({stt_elapsed:.2f}s) -> {recognized_text!r}")
        trace["input_mode"] = "simulated_voice"
        trace["input_wav"] = str(input_wav)
        trace["stt_latency_s"] = round(stt_elapsed, 3)
        input_text = recognized_text
        step += 1
    else:
        print(f"[{step}] Input (text): {args.text!r}")
        trace["input_mode"] = "text"
        input_text = args.text
        step += 1

    trace["input_text"] = input_text

    # --- Stage: router ---------------------------------------------------
    parsed, raw, router_elapsed, router_error = call_router(args.host, args.router_model, input_text)
    print(f"[{step}] Router ({router_elapsed:.2f}s) -> {raw if raw else router_error}")
    if parsed:
        print(f"    intent={parsed['intent']!r} destination={parsed.get('destination')!r} query={parsed.get('query')!r}")
    step += 1
    trace["router_latency_s"] = round(router_elapsed, 3)
    trace["parsed"] = parsed
    trace["router_error"] = router_error

    # --- Stage: VLM (only if routed to vlm_query) ------------------------
    vlm_answer = None
    if parsed and parsed.get("intent") == "vlm_query":
        image_path = Path(args.image)
        query_text = parsed.get("query") or input_text
        print(f"[{step}] VLM query on {image_path.name}: {query_text!r}")
        vlm_answer, vlm_elapsed, timed_out, vlm_error = query_moondream(
            args.host, args.vlm_model, image_path, query_text, VLM_TIMEOUT_S, None
        )
        if vlm_error:
            print(f"    error ({vlm_elapsed:.2f}s): {vlm_error}")
        else:
            print(f"    ({vlm_elapsed:.2f}s{', TIMED OUT' if timed_out else ''}) -> {vlm_answer}")
        trace["vlm_latency_s"] = round(vlm_elapsed, 3)
        trace["vlm_answer"] = vlm_answer
        step += 1

    # --- Stage: response text + TTS --------------------------------------
    response_text = synthesize_response_text(parsed, vlm_answer)
    response_wav = run_dir / "response.wav"
    tts_elapsed, duration = synthesize(response_text, response_wav)
    print(f"[{step}] Response (text + voice):")
    print(f"    text:  {response_text!r}")
    print(f"    audio: {response_wav}  ({tts_elapsed:.2f}s synth, {duration:.2f}s audio)")
    trace["response_text"] = response_text
    trace["response_wav"] = str(response_wav)
    trace["tts_out_latency_s"] = round(tts_elapsed, 3)

    (run_dir / "trace.json").write_text(json.dumps(trace, indent=2), encoding="utf-8")
    print("=" * 70)

    if args.play:
        print("Playing response audio...")
        play_wav(response_wav)


if __name__ == "__main__":
    main()
