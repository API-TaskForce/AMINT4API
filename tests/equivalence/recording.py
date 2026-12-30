"""Record one extraction and replay it, to check that a version behaves as v2.6.0 (T004).

Everything that makes two live extractions differ is replaced from outside, without changing the
pipeline: the model, the download of pages, the browser and the date. A recorded extraction can then
be replayed on any version, with no network and no cost.

A model response is stored under the hash of its complete request, and its order among identical
requests (the discovery passes and the candidate Datasheets repeat theirs, always one after another).
A request that is not in the recording stops the replay.

A case is a folder: case.json (the API and the date), model.json.gz, pages.json.gz and
expected.json.gz (every file the recorded version wrote, without times).
"""
from __future__ import annotations

import contextlib
import difflib
import gzip
import hashlib
import json
import shutil
import tempfile
import threading
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

from amint4api import crawl, llm, pipeline, runlog, snapshot
from amint4api.config import Settings

# Data that changes in every run or in every version, at any depth of a JSON file.
VOLATILE = {"seconds", "seconds_total", "fetch_seconds", "latency_s", "started_utc", "fetched_utc", "run_id",
            "git_commit", "git_dirty", "pipeline_version", "python", "snapshot"}


class ReplayError(BaseException):
    """Not an Exception: the stages catch every Exception of a call and would go on."""


# ---------------------------------------------------------------- files of a case

def write_gz(path: Path, obj) -> None:
    data = json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
    path.write_bytes(gzip.compress(data, mtime=0))


def read_gz(path: Path):
    return json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))


# ---------------------------------------------------------------- model

def plain(obj):
    """JSON data of a request or a response, SDK objects included."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json", exclude_unset=True)
    if isinstance(obj, dict):
        return {k: plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [plain(v) for v in obj]
    return obj


def request_key(params: dict) -> str:
    return hashlib.sha256(json.dumps(plain(params), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class _Turns:
    """Order of a call among the calls with the same key (safe with threads)."""

    def __init__(self):
        self.lock, self.n = threading.Lock(), defaultdict(int)

    def next(self, key: str) -> int:
        with self.lock:
            self.n[key] += 1
            return self.n[key] - 1


class RecordingMessages:
    def __init__(self, real, store: dict):
        self.real, self.store, self.turns = real, store, _Turns()

    def create(self, **params):
        key = request_key(params)
        turn = self.turns.next(key)
        entry = self.store.setdefault(key, {"request": plain(params), "answers": {}})
        try:
            resp = self.real.create(**params)
        except Exception as exc:
            entry["answers"][str(turn)] = {"error": {"type": type(exc).__name__, "message": str(exc)}}
            raise
        entry["answers"][str(turn)] = {"response": plain(resp)}
        return resp


class ReplayMessages:
    def __init__(self, store: dict):
        self.store, self.turns, self.used = store, _Turns(), set()

    def create(self, **params):
        from anthropic.types import Message
        key = request_key(params)
        turn = str(self.turns.next(key))
        answer = self.store.get(key, {}).get("answers", {}).get(turn)
        if answer is None:
            raise ReplayError(self._explain(plain(params), known=key in self.store))
        self.used.add((key, turn))
        if "error" in answer:
            raise type(answer["error"]["type"], (Exception,), {})(answer["error"]["message"])
        return Message.construct(**answer["response"])

    def unused(self) -> int:
        return sum(len(e["answers"]) for e in self.store.values()) - len(self.used)

    def _explain(self, params: dict, known: bool) -> str:
        if known:
            return "A recorded request was sent more times than in the recording."
        new = json.dumps(params, indent=1, sort_keys=True, ensure_ascii=False).replace("\\n", "\n").splitlines()
        old = [json.dumps(e["request"], indent=1, sort_keys=True, ensure_ascii=False).replace("\\n", "\n").splitlines()
               for e in self.store.values()]
        lines = set(new)
        near = max(old, key=lambda o: len(lines & set(o)), default=[])
        diff = list(difflib.unified_diff(near, new, "closest recorded request", "new request", lineterm="", n=1))
        return "A request to the model is not in the recording.\n" + "\n".join(line[:300] for line in diff[:40])


# ---------------------------------------------------------------- pages and browser

def recording_fetch(real, store: dict):
    turns = _Turns()

    def fetch(url, *args, **kwargs):
        status, text = real(url, *args, **kwargs)
        store.setdefault(url, {})[str(turns.next(url))] = [status, text]
        return status, text
    return fetch


def replay_fetch(store: dict):
    turns = _Turns()

    def fetch(url, *args, **kwargs):
        answer = store.get(url, {}).get(str(turns.next(url)))
        if answer is None:
            raise ReplayError(f"Page not in the recording, or read more times: {url}")
        return answer[0], answer[1]
    return fetch


BROWSER_FIELDS = ("clipped_removed", "frames_inlined")


def recording_render(real_render, real_apply, store: dict):
    """The browser runs as in the pipeline; what it gave for each page is kept."""
    def apply_render(entry, html, status, out_dir):
        store[entry["url"]] = {"html": html, "status": status}
        return real_apply(entry, html, status, out_dir)

    def render_pages(pages, out_dir, *args, **kwargs):
        real_render(pages, out_dir, *args, **kwargs)
        for p in pages:
            rec = store.setdefault(p["url"], {"failed": p.get("render_error")})
            rec["fields"] = {k: p[k] for k in BROWSER_FIELDS if k in p}
    return render_pages, apply_render


def replay_render(store: dict):
    def render_pages(pages, out_dir, *args, **kwargs):
        for p in pages:
            rec = store.get(p["url"])
            if rec is None:
                raise ReplayError(f"Rendered page not in the recording: {p['url']}")
            p.update(rec["fields"])
            if "failed" in rec:
                p.update(rendered=False, render_error=rec["failed"])
            else:
                snapshot.apply_render(p, rec["html"], rec["status"], out_dir)
    return render_pages


# ---------------------------------------------------------------- outputs

def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def outputs(run_dir: Path, snapshot_dir: Path) -> dict:
    """Every file of the run and of its snapshot, comparable between runs and versions."""
    out = {}
    for label, root in (("run", run_dir), ("snapshot", snapshot_dir)):
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            name = f"{label}/{path.relative_to(root).as_posix()}"
            if label == "run" and snapshot_dir in path.parents:
                continue
            if path.suffix == ".json":
                data = _strip(json.loads(path.read_text(encoding="utf-8")))
                if name == "run/run.json":        # threads finish in any order
                    data["calls"].sort(key=lambda c: json.dumps(c, sort_keys=True))
                out[name] = data
            elif path.suffix == ".gz":
                out[name] = hashlib.sha256(gzip.decompress(path.read_bytes())).hexdigest()
            else:
                out[name] = path.read_text(encoding="utf-8")
    return out


def differences(expected: dict, got: dict) -> list[str]:
    """Differences between two outputs. A newer version may add top-level fields to run.json."""
    found = [f"missing file: {n}" for n in expected if n not in got]
    found += [f"unexpected file: {n}" for n in got if n not in expected]
    for name in expected:
        a, b = expected[name], got.get(name)
        if b is None:
            continue
        if name == "run/run.json":
            b = {k: v for k, v in b.items() if k in a}
        if a != b:
            text = [x if isinstance(x, str) else json.dumps(x, indent=1, sort_keys=True, ensure_ascii=False)
                    for x in (a, b)]
            diff = difflib.unified_diff(text[0].splitlines(), text[1].splitlines(), "expected", "got", lineterm="", n=0)
            found.append(f"{name}:\n" + "\n".join(line[:300] for line in list(diff)[:20]))
    return found


# ---------------------------------------------------------------- run

@contextlib.contextmanager
def replaced(*changes):
    """Set attributes for a while: (object, name, value)."""
    old = [(o, n, getattr(o, n)) for o, n, _ in changes]
    try:
        for o, n, v in changes:
            setattr(o, n, v)
        yield
    finally:
        for o, n, v in reversed(old):
            setattr(o, n, v)


def run_case(api: dict, date: str, *, client, fetch, render_pages, apply_render=None, standalone=False) -> dict:
    """The complete pipeline, in a temporary folder, with the given model, pages and date. With
    `standalone`, through extract_datasheet() (2.6.1) instead of the function of the experiment."""
    work = Path(tempfile.mkdtemp(prefix="amint4api-"))
    real_snapshot = pipeline.snapshot
    try:
        with replaced((llm, "Anthropic", lambda **kwargs: client(**kwargs)),
                      (llm, "api_key", llm.api_key if apply_render else lambda: "replay"),
                      (crawl, "fetch", fetch), (snapshot, "fetch", fetch),
                      (snapshot, "render_pages", render_pages),
                      (snapshot, "apply_render", apply_render or snapshot.apply_render),
                      (pipeline, "snapshot", lambda *a, **k: real_snapshot(*a, **{**k, "date": date})),
                      *((m, "EVALUATION_DIR", work) for m in (pipeline, runlog, snapshot))):
            if standalone:
                from amint4api import extract_datasheet
                extract_datasheet(api["name"], api["seed_url"], work, domains=api["domains"], api_key="replay")
                run_dir = work
            else:
                run_dir = pipeline.run_pipeline(dict(api), Settings())[0].dir
        meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        return outputs(run_dir, work / meta["snapshot"])
    finally:
        shutil.rmtree(work, ignore_errors=True)


def record(case: Path, api: dict, date: str) -> dict:
    """Record a case with the installed version. It calls whatever `llm.Anthropic`, `crawl.fetch` and
    `snapshot.render_pages` are: the real ones cost money."""
    real_client, model, pages, rendered = llm.Anthropic, {}, {}, {}
    messages = {}

    def client(**kwargs):                     # one client per stage, one order of requests
        if "shared" not in messages:
            messages["shared"] = RecordingMessages(real_client(**kwargs).messages, model)
        return SimpleNamespace(messages=messages["shared"])

    render_pages, apply_render = recording_render(snapshot.render_pages, snapshot.apply_render, rendered)
    try:
        expected = run_case(api, date, client=client, fetch=recording_fetch(crawl.fetch, pages),
                            render_pages=render_pages, apply_render=apply_render)
    finally:                                  # a failed recording also costs money: keep what it gave
        case.mkdir(parents=True, exist_ok=True)
        write_gz(case / "model.json.gz", model)
        write_gz(case / "pages.json.gz", {"fetched": pages, "rendered": rendered})
    (case / "case.json").write_text(json.dumps(
        {"api": api, "date": date, "recorded_with": pipeline.__version__}, indent=2) + "\n", encoding="utf-8")
    write_gz(case / "expected.json.gz", expected)
    return expected


def replay(case: Path, standalone: bool = False) -> tuple[dict, dict, int]:
    """(expected outputs, outputs of the installed version, recorded answers it did not ask for)."""
    meta = json.loads((case / "case.json").read_text(encoding="utf-8"))
    pages = read_gz(case / "pages.json.gz")
    messages = ReplayMessages(read_gz(case / "model.json.gz"))
    models = SimpleNamespace(retrieve=lambda model: None)      # the check of the key, new in 2.6.1
    got = run_case(meta["api"], meta["date"], client=lambda **kw: SimpleNamespace(messages=messages, models=models),
                   fetch=replay_fetch(pages["fetched"]), render_pages=replay_render(pages["rendered"]),
                   standalone=standalone)
    return read_gz(case / "expected.json.gz"), got, messages.unused()
