"""
Shared prompt-building and Ollama call logic for the command-router
evaluation (thesis Table 4.4 / tab:router-comparison).

Both smoke_test.py and eval_router.py import from here, so smoke-testing
exercises the exact same code path as the full harness (lesson learned from
the earlier Moondream VLM eval, where an untested code path hid a real bug).

Substitution note: the thesis describes the router as served via
llama.cpp/llama-server with a hand-written GBNF grammar
(final_book/chapters/ch3_design_implementation.tex, Listing lst:gbnf).
This harness instead uses Qwen2.5-1.5B-Instruct served through Ollama with
the `format` request parameter (JSON-schema-constrained structured output).
Ollama compiles that schema into an equivalent constrained grammar
internally, so it is a close technical analog of the GBNF approach, not an
unrelated stand-in - but it is a substitution, not a literal reproduction of
the llama.cpp path, and every place this evaluation's numbers are reported
must say so.
"""

import json
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).parent
SEMANTIC_MAP_PATH = ROOT / "semantic_map.yaml"

INTENTS = ["navigate", "stop", "vlm_query", "teach_location", "chat", "unknown"]

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "destination": {"type": ["string", "null"]},
        "query": {"type": ["string", "null"]},
    },
    "required": ["intent", "destination", "query"],
}

SYSTEM_PROMPT_TEMPLATE = """You are the command router for an AI-enhanced autonomous wheelchair. Read the single latest user utterance and output ONLY a JSON object with exactly three fields: "intent", "destination", "query".

intent - exactly one of these six values:
  navigate       - user wants to move to a named place (e.g. "take me to the kitchen", "go to the bedroom").
  stop           - user wants the wheelchair to stop or cancel the current motion right now (e.g. "stop", "halt", "cancel that").
  vlm_query      - user is asking what the camera currently sees, or asking about an object/person/obstacle in front of the wheelchair right now (e.g. "what is in front of me", "is there a chair here", "describe the room").
  teach_location - user wants the CURRENT physical position saved under a new place name (e.g. "remember this spot as the office", "save this as my reading corner").
  chat           - ordinary conversation, small talk, opinions, or general knowledge questions unrelated to moving the wheelchair or the camera (e.g. "how are you", "tell me a joke", "what is the capital of France").
  unknown        - the utterance is unclear, empty, unrelated gibberish, or you genuinely cannot classify it into any of the above.

destination - ONLY for intent=navigate or intent=teach_location: the lowercase_snake_case place name. For navigate, it MUST be copied verbatim from the Known locations list below - never invent, translate, or guess a name that is not in that list; if the place the user asked for is not in the list, set intent to unknown and destination to null. For teach_location, destination is the NEW name the user gave (it does not need to already be in the list). For every other intent, destination is null.

query - ONLY for intent=vlm_query (a short phrase describing what to look for) or intent=chat (the user's message, restated). For every other intent, query is null.

Known locations: {known_locations}

Output strict JSON only. No explanation, no markdown, no extra fields."""


def load_semantic_map(path=SEMANTIC_MAP_PATH):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data["locations"]


def build_system_prompt(semantic_map_path=SEMANTIC_MAP_PATH):
    locations = load_semantic_map(semantic_map_path)
    known_locations = ", ".join(sorted(locations.keys()))
    return SYSTEM_PROMPT_TEMPLATE.format(known_locations=known_locations)


def call_router(host, model, utterance, semantic_map_path=SEMANTIC_MAP_PATH, timeout=30):
    """Returns (parsed_dict_or_None, raw_content_str, elapsed_s, error_str_or_None)."""
    import time

    system_prompt = build_system_prompt(semantic_map_path)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": utterance},
        ],
        "stream": False,
        "format": RESPONSE_SCHEMA,
        "options": {"temperature": 0, "num_predict": 64},
    }
    start = time.perf_counter()
    error = None
    raw_content = ""
    parsed = None
    try:
        resp = requests.post(f"{host}/api/chat", json=payload, timeout=timeout)
        resp.raise_for_status()
        raw_content = resp.json()["message"]["content"]
        parsed = json.loads(raw_content)
        if not isinstance(parsed, dict) or set(parsed.keys()) != {"intent", "destination", "query"}:
            error = f"schema mismatch: keys={list(parsed.keys()) if isinstance(parsed, dict) else type(parsed)}"
            parsed = None
        elif parsed.get("intent") not in INTENTS:
            error = f"invalid intent value: {parsed.get('intent')!r}"
    except json.JSONDecodeError as e:
        error = f"invalid JSON: {e}"
    except Exception as e:  # noqa: BLE001 - surfaced in results for manual inspection
        error = str(e)
    elapsed = time.perf_counter() - start
    return parsed, raw_content, elapsed, error


def normalize_destination(value):
    if value is None:
        return None
    return value.strip().lower().replace(" ", "_").replace("-", "_")
