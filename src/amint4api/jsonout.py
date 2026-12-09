"""Read the JSON object an LLM returned and check it against a JSON Schema."""
from __future__ import annotations

import json
import re

from jsonschema import Draft202012Validator

FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def extract_json(text: str) -> dict:
    """Return the last JSON object in the text (fenced or bare)."""
    candidates = FENCE.findall(text)
    if not candidates:
        # Bare objects: scan left to right and keep only top-level objects,
        # skipping over each one once it parses (so inner objects are not candidates).
        decoder = json.JSONDecoder()
        i = 0
        while i < len(text):
            if text[i] == "{":
                try:
                    obj, end = decoder.raw_decode(text, i)
                    candidates.append(json.dumps(obj))
                    i = end
                    continue
                except json.JSONDecodeError:
                    pass
            i += 1
    for cand in reversed(candidates):
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    raise ValueError("No JSON object found in the model output.")


def schema_errors(obj: dict, schema: dict) -> list[str]:
    v = Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in v.iter_errors(obj)]
