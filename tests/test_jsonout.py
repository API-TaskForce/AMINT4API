import pytest

from amint4api.jsonout import extract_json


def test_extract_fenced():
    assert extract_json('Here:\n```json\n{"a": {"b": 1}}\n```') == {"a": {"b": 1}}


def test_extract_bare_returns_outer_object():
    text = 'I searched.\n{"api_name": "M", "sources": [{"url": "https://x.com", "confidence": 1}]}'
    assert extract_json(text)["api_name"] == "M"


def test_extract_last_top_level_object():
    assert extract_json('{"draft": 1} then {"final": {"x": 2}}') == {"final": {"x": 2}}


def test_no_json():
    with pytest.raises(ValueError):
        extract_json("no json here")
