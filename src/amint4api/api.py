"""The public function of the package: a Datasheet from the name and the URL of an API."""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import anthropic

from . import BASE_VERSION, __version__, safe_network
from .config import Settings
from .control import CancelStop, Control, LimitStop, Progress
from .domains import official_domain
from .errors import (Cancelled, ExtractionError, InvalidCredential, InvalidInput, LimitReached, NoSourcesFound,
                     ProviderError)
from .llm import LLMClient
from .pipeline import run_pipeline

MAX_NAME, MAX_URL = 200, 2000
MISSING_PAGE = {"HTTP 404", "HTTP 410"}       # a page that does not exist is not lost information
PAGE_ID = re.compile(r":(S\d+)")


@dataclass(frozen=True)
class ExtractionResult:
    """What an extraction gives. A generated Datasheet is a draft: a person must review it."""
    datasheet: str                  # ACM2YAML text; its comments cite the ids of `facts`
    valid: bool
    errors: list[str]
    warnings: list[str]
    facts: list[dict]               # each with its evidence: page URL and quote
    conflicts: list[dict]           # facts whose sources disagree
    incomplete: bool                # something that should have been read was not
    failed_calls: list[dict]        # stage, url (None if it is not about one page) and reason
    failed_pages: list[dict]        # url and reason
    cost_usd: float
    seconds: float
    package_version: str
    base_version: str
    model: str


def extract_datasheet(name: str, url: str, workdir: str | Path, *, domains: list[str] | None = None,
                      api_key: str | None = None, max_cost_usd: float | None = None,
                      on_progress: Callable[[Progress], None] | None = None,
                      cancel: threading.Event | None = None) -> ExtractionResult:
    """Generate the Datasheet of an API from its public documentation.

    `workdir` must be new or empty, and holds every file. `domains` are the official domains of the
    API; by default, the domain of `url`. `api_key` is the key of the model provider; by default,
    ANTHROPIC_API_KEY. It blocks for some minutes and cannot run inside an asyncio loop.

    With `max_cost_usd`, no request is sent once that cost is reached; the ones in progress finish and
    are paid. `on_progress` is called when each stage starts and finishes. Setting `cancel` stops the
    extraction before its next request.
    """
    api = _api(name, url, domains)
    workdir = _workdir(workdir)
    _check_limit(max_cost_usd)
    _no_asyncio_loop()
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise InvalidCredential("The key of the model provider is missing.")
    settings = Settings()
    control = Control(api_key=key, max_cost_usd=max_cost_usd, on_progress=on_progress, cancel=cancel)
    settings.llm.control = control
    _check_access(settings)
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        with safe_network.protected():
            run_pipeline(api, settings, workdir=workdir)
    except LimitStop:
        raise LimitReached(f"The spending limit of {max_cost_usd} USD was reached.", _spent(control)) from None
    except CancelStop:
        raise Cancelled("The extraction was cancelled.", _spent(control)) from None
    except ExtractionError as exc:
        exc.cost_usd = _spent(control)
        failed = _failed_calls(workdir)
        if isinstance(exc, NoSourcesFound) and failed and not exc.failed_pages:
            # Nothing was found because the calls failed, not because there is nothing.
            raise ProviderError(f"The model provider failed: {failed[0]['reason']}", exc.cost_usd) from exc
        raise
    except Exception as exc:
        if getattr(exc, "call_record", None) is None:      # not a call to the model: a fault
            raise
        raise ProviderError(f"The model provider failed: {type(exc).__name__}: {exc}", _spent(control)) from exc
    return _result(workdir)


# ---------------------------------------------------------------- input

def _api(name: str, url: str, domains: list[str] | None) -> dict:
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME or not name.strip().isprintable():
        raise InvalidInput(f"The name must be one line of 1 to {MAX_NAME} characters.")
    name = name.strip()
    default = _domain_of(url)
    if domains is None:
        domains = [default]
    elif not isinstance(domains, (list, tuple)) or not domains:
        raise InvalidInput("The official domains must be a list with at least one domain.")
    else:
        domains = [_checked_domain(d) for d in domains]
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "api"
    return {"slug": slug, "name": name, "seed_url": url, "domains": domains}


def _domain_of(url: str) -> str:
    problem = InvalidInput("The URL must be a public http or https address, such as https://example.com/pricing.")
    if not isinstance(url, str) or len(url) > MAX_URL or not url.isprintable() or " " in url:
        raise problem
    try:
        parts = urlsplit(url)
        parts.port                             # raises if it is not a number
    except ValueError:
        raise problem from None
    if parts.scheme not in ("http", "https") or parts.username is not None or parts.password is not None:
        raise problem
    domain = official_domain(url)
    if not domain:
        raise problem
    return domain


def _checked_domain(domain: str) -> str:
    if not isinstance(domain, str) or not re.fullmatch(r"[A-Za-z0-9.-]+", domain) or not official_domain(f"https://{domain}"):
        raise InvalidInput(f"Not a public domain: {domain!r}. Write it as example.com.")
    return domain.lower()


def _workdir(workdir: str | Path) -> Path:
    path = Path(workdir).resolve()
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise InvalidInput("The working folder must be new or empty.")
    return path


def _check_limit(max_cost_usd: float | None) -> None:
    if max_cost_usd is not None and (isinstance(max_cost_usd, bool) or not isinstance(max_cost_usd, (int, float))
                                     or not math.isfinite(max_cost_usd) or max_cost_usd <= 0):
        raise InvalidInput("The spending limit must be a number greater than 0.")


def _no_asyncio_loop() -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    raise RuntimeError("extract_datasheet() cannot run inside an asyncio loop: use another process or thread.")


def _check_access(settings: Settings) -> None:
    """A wrong key would not stop the pipeline: it would fail in every page and give nothing."""
    try:
        LLMClient(settings.llm).check_access()
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise InvalidCredential("The model provider refused the key.") from exc
    except anthropic.APIError as exc:
        raise ProviderError(f"The model provider failed: {type(exc).__name__}: {exc}") from exc


# ---------------------------------------------------------------- result, from the files of the run

def _read(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _spent(control: Control) -> float:
    return round(control.spent, 6)


def _pages(workdir: Path) -> list[dict]:
    snapshot = _read(workdir / "run.json", {}).get("snapshot")
    return _read(workdir / snapshot / "index.json", {}).get("pages", []) if snapshot else []


def _failed_calls(workdir: Path) -> list[dict]:
    """Calls that failed, and answers that could not be read even after asking for a repair. The stages
    go on without them, as in v2.6.0, so nothing else in the result tells it."""
    url_of = {p["id"]: p["url"] for p in _pages(workdir)}
    found = []

    def add(stage: str, reason: str, url: str | None = None) -> None:
        item = {"stage": stage, "url": url, "reason": reason}
        if item not in found:
            found.append(item)

    for call in _read(workdir / "run.json", {}).get("calls", []):
        if call["error"] and not call["agent"].endswith(":repair"):       # a failed repair is listed below
            page = PAGE_ID.search(call["agent"])
            add(call["stage"], call["error"], url_of.get(page.group(1)) if page else None)
    for path in sorted(workdir.glob("discovery*/*.json")):
        agent = _read(path)
        if agent["parsed"] is None and not any(e.startswith("call failed") for e in agent["errors"]):
            add("S1", f"unreadable answer of the agent {agent['agent']}")
    for page in _read(workdir / "routing.json", {}).get("pages", []):
        if page.get("kept_because") == "invalid answer":
            add("S3", "unreadable answer", page["url"])
    for path in sorted(p for p in workdir.glob("facts/*.json") if p.name != "summary.json"):
        for fact in _read(path):
            if "error" in fact and not fact["error"].startswith("call failed"):
                add("S4", f"unreadable answer of the extractor {fact['extractor']}", fact["url"])
    return found


def _result(workdir: Path) -> ExtractionResult:
    run, validation = _read(workdir / "run.json"), _read(workdir / "validation.json")
    facts = _read(workdir / "registry.json")["facts"]
    failed_calls = _failed_calls(workdir)
    failed_pages = [{"url": p["url"], "reason": p["error"]} for p in _pages(workdir) if "error" in p]
    return ExtractionResult(
        datasheet=(workdir / "datasheet.yaml").read_text(encoding="utf-8"),
        valid=validation["valid"], errors=validation["errors"], warnings=validation["warnings"],
        facts=facts, conflicts=[f for f in facts if f["conflict"] or f.get("window_conflict")],
        incomplete=bool(failed_calls) or any(p["reason"] not in MISSING_PAGE for p in failed_pages),
        failed_calls=failed_calls, failed_pages=failed_pages,
        cost_usd=run["totals"]["cost_usd"], seconds=run["totals"]["seconds"],
        package_version=__version__, base_version=BASE_VERSION, model=run["settings"]["llm"]["model"])
