"""Progress, spending limit and cancellation of an extraction (T021). Free and without network."""
import json
import threading

import pytest
from test_api import KEY, NAME, URL, Model, extract, synthetic, synthetic_world  # noqa: F401  (fixture)

import amint4api
from amint4api import cli
from amint4api.control import Control, Stop

STAGES = ["discovery", "snapshot", "routing", "extraction", "merge", "generation"]


def record(tmp_path):
    return json.loads((tmp_path / "job" / "run.json").read_text(encoding="utf-8"))


@pytest.fixture
def sent(monkeypatch):
    """The prompts that reached the model."""
    prompts, original = [], Model.create

    def create(self, **params):
        prompts.append(params["messages"][0]["content"])
        return original(self, **params)
    monkeypatch.setattr(Model, "create", create)
    return prompts


# ---------------------------------------------------------------- progress

def test_progress(tmp_path):
    seen = []
    r = extract(tmp_path / "job", on_progress=seen.append)
    assert [(p.stage, p.state) for p in seen] == [(s, state) for s in STAGES for state in ("started", "finished")]
    costs = [p.cost_usd for p in seen]
    assert costs[0] == 0 and costs == sorted(costs) and costs[-1] == pytest.approx(r.cost_usd, abs=1e-4)


def test_an_error_in_on_progress_does_not_stop_the_extraction(tmp_path):
    def broken(progress):
        raise ValueError("the service has a fault")
    assert extract(tmp_path / "job", on_progress=broken).valid


# ---------------------------------------------------------------- limit

def test_limit(tmp_path, sent):
    seen = []
    full = extract(tmp_path / "full").cost_usd
    everything = len(sent)
    sent.clear()
    with pytest.raises(amint4api.LimitReached) as e:
        extract(tmp_path / "job", max_cost_usd=full * 0.9, on_progress=seen.append)
    assert full * 0.9 <= e.value.cost_usd <= full and 0 < len(sent) < everything
    assert record(tmp_path)["totals"]["cost_usd"] == pytest.approx(e.value.cost_usd, abs=1e-4)
    assert seen[-1].state == "started"                     # the stage it was in did not finish
    assert not (tmp_path / "job" / "validation.json").exists()


def test_a_limit_that_the_first_request_passes(tmp_path, sent):
    with pytest.raises(amint4api.LimitReached) as e:
        extract(tmp_path / "job", max_cost_usd=1e-9)
    assert len(sent) <= 4 and e.value.cost_usd > 0          # the agents that were already in progress


def test_a_limit_that_is_not_reached(tmp_path):
    assert extract(tmp_path / "job", max_cost_usd=1).valid


def test_the_limit_stops_a_stage_that_goes_on_after_errors(tmp_path, sent):
    """S3 and S4 catch the errors of each page and continue: a normal exception would not stop them."""
    costs = {}
    extract(tmp_path / "full", on_progress=lambda p: costs.setdefault((p.stage, p.state), p.cost_usd))
    sent.clear()
    limit = (costs["routing", "started"] + costs["routing", "finished"]) / 2
    with pytest.raises(amint4api.LimitReached):
        extract(tmp_path / "job", max_cost_usd=limit)
    assert any("# Page Classification" in p for p in sent) and not any(" Extractor\n" in p for p in sent)


@pytest.mark.parametrize("bad", [0, -1, "1", True, float("nan"), float("inf")])
def test_invalid_limit(tmp_path, bad):
    with pytest.raises(amint4api.InvalidInput):
        extract(tmp_path / "job", max_cost_usd=bad)
    assert Model.keys == []


# ---------------------------------------------------------------- cancellation

@pytest.mark.parametrize("stage", STAGES)
def test_cancel(tmp_path, sent, stage):
    cancel, before = threading.Event(), []

    def on_progress(p):
        if (p.stage, p.state) == (stage, "started"):
            cancel.set()
            before.append(len(sent))
    with pytest.raises(amint4api.Cancelled) as e:
        extract(tmp_path / "job", cancel=cancel, on_progress=on_progress)
    assert before == [len(sent)]                           # no request after the cancellation
    assert (e.value.cost_usd > 0) == (stage != "discovery")


def test_cancelled_before_starting(tmp_path, sent):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(amint4api.Cancelled):
        extract(tmp_path / "job", cancel=cancel)
    assert sent == []


def test_requests_in_progress_finish_and_are_counted(tmp_path, monkeypatch):
    """Cancel while the four discovery agents wait for the model."""
    cancel, barrier, original = threading.Event(), threading.Barrier(4), Model.create

    def create(self, **params):
        if not cancel.is_set():
            barrier.wait(10)
            cancel.set()
        return original(self, **params)
    monkeypatch.setattr(Model, "create", create)
    with pytest.raises(amint4api.Cancelled) as e:
        extract(tmp_path / "job", cancel=cancel)
    assert len(record(tmp_path)["calls"]) >= 3 and e.value.cost_usd > 0


# ---------------------------------------------------------------- errors, record and command

def test_errors_and_signal():
    assert issubclass(amint4api.LimitReached, amint4api.ExtractionError)
    assert issubclass(amint4api.Cancelled, amint4api.ExtractionError)
    assert not issubclass(Stop, Exception)                 # the stages catch every Exception


def test_the_cost_is_safe_with_threads():
    control = Control(api_key=KEY)
    threads = [threading.Thread(target=lambda: [control.spend(0.001) for _ in range(1000)]) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert control.spent == pytest.approx(8)


def test_command_with_a_limit(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    with pytest.raises(SystemExit) as e:
        cli.main(["datasheet", "--name", NAME, "--url", URL, "--workdir", str(tmp_path / "job"), "--max-cost", "0.02"])
    out = capsys.readouterr()
    assert e.value.code == 1 and "LimitReached" in out.err and "discovery started" in out.out
