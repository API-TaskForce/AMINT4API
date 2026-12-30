"""Run directory and run.json (S7)."""
from __future__ import annotations

import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import BASE_VERSION, __version__
from .config import EVALUATION_DIR, REPO_ROOT, Settings


def _git(*args: str) -> str | None:
    if not (REPO_ROOT / ".git").exists():      # installed package: Git would answer for another repository
        return None
    try:
        return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:
        return None


class Run:
    def __init__(self, api_slug: str, settings: Settings, runs_dir: Path | None = None,
                 label: str | None = None, folder: Path | None = None):
        self.started = datetime.now(timezone.utc)
        self.run_id = self.started.strftime("%Y%m%dT%H%M%SZ") + (f"-{label}" if label else "")
        self.dir = folder or (runs_dir or EVALUATION_DIR / "runs") / __version__ / api_slug / self.run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.calls: list[dict] = []
        self.stages: dict[str, dict] = {}
        self.meta = {
            "pipeline_version": __version__,
            "base_version": BASE_VERSION,
            "git_commit": _git("rev-parse", "HEAD"),
            # Run outputs, scores and snapshots (data, appended by pool runs) are excluded: an earlier run in the same session must not mark this one dirty.
            "git_dirty": bool(_git("--no-optional-locks", "status", "--porcelain", "--", ".",
                                   ":(exclude)evaluation/runs",
                                   ":(exclude)evaluation/scores",
                                   ":(exclude)evaluation/snapshots")),
            "api": api_slug,
            "run_id": self.run_id,
            "label": label,
            "started_utc": self.started.isoformat(),
            "python": platform.python_version(),
            "settings": settings.as_dict(),
        }

    def write_json(self, relpath: str, obj) -> Path:
        path = self.dir / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def add_call(self, record) -> None:
        self.calls.append(record.as_dict())

    def stage(self, name: str, seconds: float, **extra) -> None:
        self.stages[name] = {"seconds": round(seconds, 3), **extra}

    def close(self) -> Path:
        totals = {
            "calls": len(self.calls),
            "requests": sum(c["requests"] for c in self.calls),
            "input_tokens": sum(c["input_tokens"] for c in self.calls),
            "output_tokens": sum(c["output_tokens"] for c in self.calls),
            "web_search_requests": sum(c["web_search_requests"] for c in self.calls),
            "long_tier_requests": sum(c["long_tier_requests"] for c in self.calls),
            "truncated_calls": sum(c.get("stop_reason") == "max_tokens" for c in self.calls),
            "cost_usd": round(sum(c["cost_usd"] for c in self.calls), 6),
            "seconds": round((datetime.now(timezone.utc) - self.started).total_seconds(), 3),
        }
        if totals["truncated_calls"]:
            print(f"WARNING: {totals['truncated_calls']} call(s) stopped at max_tokens; their answers are cut.")
        return self.write_json("run.json", {**self.meta, "stages": self.stages, "calls": self.calls,
                                            "totals": totals})
