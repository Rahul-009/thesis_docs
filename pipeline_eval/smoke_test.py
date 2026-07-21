"""
Quick sanity check of the full pipeline (TTS->STT->router->[VLM]->TTS)
against one vlm_query item and one navigate item, before running the full
13-item test_set.json. Matches the smoke_test.py convention already used in
router_eval/, vlm_eval/, and speech_eval/.

Usage:
    venv\\Scripts\\python smoke_test.py
"""

import json

from pipeline_common import run_pipeline_item

ITEMS = [
    {"id": 1, "category": "vlm_query", "utterance": "Hey, what room is this?",
     "image": "kitchen.jpg", "type": "open", "accept_keywords": ["kitchen"]},
    {"id": 9, "category": "navigate", "utterance": "take me to the kitchen",
     "expected_intent": "navigate", "expected_destination": "kitchen", "grading_rule": "exact"},
]


def main():
    for item in ITEMS:
        print(f"--- item {item['id']} ({item['category']}): {item['utterance']!r} ---")
        rec = run_pipeline_item(item, tag="smoke_")
        print(json.dumps(rec, indent=2))
        print()


if __name__ == "__main__":
    main()
