"""The installed version sends the same requests and writes the same files as v2.6.0 (T006).

Free and without network: it replays the recorded cases (see recording.py).
"""
import json
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import recording  # noqa: E402

from amint4api import api, generation, routing  # noqa: E402

CASES = sorted(p.parent for p in (Path(__file__).resolve().parent / "cases").glob("*/case.json"))
SYNTHETIC = next(c for c in CASES if c.name == "synthetic")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the test tried to use the network")
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_same_requests_and_same_files(case):
    assert json.loads((case / "case.json").read_text())["recorded_with"] == "2.6.0"
    expected, got, unused = recording.replay(case)
    assert recording.differences(expected, got) == []
    assert unused == 0                        # it asked for everything v2.6.0 asked for


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_same_result_through_the_public_function(case, monkeypatch):
    if case is SYNTHETIC:                     # `.test` is a reserved name, not a public domain
        monkeypatch.setattr(api, "official_domain", lambda url: "acme.test")
    expected, got, unused = recording.replay(case, standalone=True)
    for out in (expected, got):               # the slug comes from the name, not from apis.yaml
        for data in out.values():
            if isinstance(data, dict):
                data.pop("api", None)
    assert recording.differences(expected, got) == []
    assert unused == 0


# ---------------------------------------------------------------- the test detects changes

def test_a_changed_prompt_is_detected(monkeypatch):
    original = routing.classify_page

    def changed(page, text, template, *args):
        return original(page, text, template.replace("## PAGE", "## Page"), *args)
    monkeypatch.setattr(routing, "classify_page", changed)
    with pytest.raises(recording.ReplayError, match="(?s)-## PAGE.*\\+## Page"):
        recording.replay(SYNTHETIC)


def test_a_changed_setting_is_detected(monkeypatch):
    original = recording.Settings

    def changed():
        s = original()
        s.llm.max_tokens = 32_000
        return s
    monkeypatch.setattr(recording, "Settings", changed)
    with pytest.raises(recording.ReplayError):
        recording.replay(SYNTHETIC)


def test_a_missing_request_is_detected(monkeypatch):
    original = recording.Settings

    def changed():
        s = original()
        s.generation.candidates = 2
        return s
    monkeypatch.setattr(recording, "Settings", changed)
    expected, got, unused = recording.replay(SYNTHETIC)
    assert unused == 1 and recording.differences(expected, got)


def test_a_changed_output_is_detected(monkeypatch):
    monkeypatch.setattr(generation, "prune_endpoints", lambda ds, registry: ds.pop("max_power") and ["max_power"])
    expected, got, _ = recording.replay(SYNTHETIC)
    assert not recording.differences(expected, expected)
    assert any(d.startswith("run/datasheet.yaml") for d in recording.differences(expected, got))


# ---------------------------------------------------------------- the synthetic case covers what it says

def test_the_synthetic_case_covers_the_difficult_paths():
    out = recording.read_gz(SYNTHETIC / "expected.json.gz")
    calls = out["run/run.json"]["calls"]
    agents = [c["agent"] for c in calls]
    assert sum(c["requests"] == 2 for c in calls if c["agent"] == "core") == 3          # paused web search
    assert any(a.startswith("route:") and a.endswith(":repair") for a in agents)        # JSON to repair
    assert [c["agent"].split(":")[0] for c in calls if c["error"]] == ["rate_limits"]   # failed call
    assert out["run/facts/summary.json"]["stats"]["pricing"]["unverified"] == 1         # invented quote
    assert sum(f["conflict"] for f in out["run/registry.json"]["facts"]) == 1           # contradiction
    assert "fix:1" in agents and out["run/validation.json"]["valid"]                    # corrected Datasheet
    pages = {p["url"].rsplit("/", 1)[-1]: p for p in out["snapshot/index.json"]["pages"]}
    assert pages["pricing"]["rendered"] and "error" in pages["gone"]
    assert pages["limits"]["fetched_url"].startswith("https://www.") and "shorter" in pages["limits"]["render_error"]
    assert pages["api"]["render_error"] == "TargetClosedError"
