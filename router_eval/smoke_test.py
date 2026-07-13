"""
Run this BEFORE eval_router.py. Hits the real router_common.call_router()
code path (not a simplified stand-in) with one hand-picked utterance per
major intent bucket, and prints/asserts on the raw response so a bug like
the Moondream template bug from the VLM eval would be caught here first.
"""

from router_common import call_router

HOST = "http://localhost:11434"
MODEL = "qwen2.5:1.5b-instruct"

CASES = [
    ("navigate (known)", "take me to the kitchen"),
    ("true multi-destination", "go to the kitchen, then the bedroom"),
    ("out-of-map", "take me to the garage"),
    ("vlm_query", "what's in front of me"),
    ("chat", "how is your day going"),
]

if __name__ == "__main__":
    print(f"Smoke-testing router_common.call_router against {MODEL} on {HOST}\n")
    all_ok = True
    for label, utterance in CASES:
        parsed, raw, elapsed, error = call_router(HOST, MODEL, utterance)
        status = "OK " if not error else "ERR"
        print(f"[{status}] {label:24s} ({elapsed:.2f}s)  utterance={utterance!r}")
        print(f"        raw response: {raw!r}")
        if error:
            print(f"        error: {error}")
            all_ok = False
        else:
            print(f"        parsed: {parsed}")
            assert isinstance(parsed, dict), "parsed response is not a dict"
            assert parsed["intent"] in {"navigate", "stop", "vlm_query", "teach_location", "chat", "unknown"}, \
                f"intent {parsed['intent']!r} not in allowed enum"
        print()

    if all_ok:
        print("All smoke tests returned valid schema-conforming JSON. Safe to run eval_router.py.")
    else:
        print("One or more smoke tests errored - fix router_common.py before running the full harness.")
