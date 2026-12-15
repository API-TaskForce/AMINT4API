"""Render again, with the current S2 (D29: visible frames copied into the page), only the pages of a
snapshot that may hold a frame: an <iframe> outside <noscript>, or an empty custom element (a web
component whose content lives in its shadow root, where a frame may be). A page is replaced only when at least one frame was
copied into it; every other page, and the raw HTML of all of them, stay as they are, so the pool
keeps the date it was judged on. `index.json` records the run and each replaced page.

    python evaluation/tools/rerender_frames.py openmeteo 2026-12-15
"""
from __future__ import annotations

import copy
import gzip
import json
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from amint4api.snapshot import render_pages  # noqa: E402

NOSCRIPT = re.compile(r"<noscript\b.*?</noscript>", re.S | re.I)
EMPTY_CUSTOM = re.compile(r"<([a-z][a-z0-9]*-[a-z0-9-]+)\b[^>]*>\s*</\1>", re.I)


def may_hold_a_frame(html: str) -> bool:
    html = NOSCRIPT.sub("", html)
    return "<iframe" in html.lower() or bool(EMPTY_CUSTOM.search(html))


def main(slug: str, name: str) -> None:
    snap = ROOT / "evaluation" / "snapshots" / slug / name
    index_path = snap / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    todo = []
    for p in index["pages"]:
        if "error" in p:
            continue
        src = snap / (f"{p['id']}.rendered.html.gz" if p.get("rendered") else f"{p['id']}.html.gz")
        if src.exists() and may_hold_a_frame(gzip.decompress(src.read_bytes()).decode("utf-8", errors="replace")):
            todo.append(p)
    print(f"{snap}: {len(todo)} of {len(index['pages'])} pages may hold a frame", flush=True)
    replaced = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        trial = [copy.deepcopy(p) for p in todo]
        render_pages(trial, tmp)
        for old, new in zip(todo, trial):
            if not new.get("rendered") or not new.get("frames_inlined"):
                continue
            for suffix in (".rendered.html.gz", ".md"):
                shutil.copyfile(tmp / f"{new['id']}{suffix}", snap / f"{new['id']}{suffix}")
            replaced.append({"id": new["id"], "frames_inlined": new["frames_inlined"],
                             "md_chars_before": old.get("md_chars"), "md_chars_after": new["md_chars"]})
            old.clear()
            old.update(new)
            old["rerendered_utc"] = datetime.now(timezone.utc).isoformat()
    ok = [p for p in index["pages"] if "error" not in p]
    index["stats"]["approx_tokens"] = sum(p.get("approx_tokens", 0) for p in ok)
    index.setdefault("frames_rerender", []).append({"utc": datetime.now(timezone.utc).isoformat(),
                                                    "candidates": len(todo), "replaced": replaced})
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{snap}: {len(replaced)} pages replaced: {replaced}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
