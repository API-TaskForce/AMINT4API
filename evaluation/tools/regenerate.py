"""Targeted test of an S6 change: run S6 again, with the current code and prompts, on the registries
(S5 output) of the runs of an earlier version, and score each new Datasheet. S1-S5 are not run again,
so the comparison isolates S6. The new runs go to evaluation/runs_s6/<current version>/<api>/, apart
from the runs of the study, and are never mixed with them.

    python evaluation/tools/regenerate.py 2.5.0.dev3 mailersend lettermint
"""
from __future__ import annotations

import json
import statistics as st
import sys

from amint4api import __version__
from amint4api.cli import load_api
from amint4api.config import EVALUATION_DIR, Settings
from amint4api.generation import generate
from amint4api.runlog import Run
from amint4api.score import score_files


def main(from_version: str, slugs: list[str]) -> None:
    out_dir = EVALUATION_DIR / "runs_s6"
    summary = {}
    for slug in slugs:
        api = load_api(slug)
        reference = EVALUATION_DIR / "references" / slug / "datasheet.yaml"
        old_scores, new_scores = [], []
        for src in sorted((EVALUATION_DIR / "runs" / from_version / slug).glob("*-run")):
            if not (src / "registry.json").exists():
                continue
            registry = json.loads((src / "registry.json").read_text(encoding="utf-8"))
            meta = json.loads((src / "run.json").read_text(encoding="utf-8"))
            date = str(meta.get("snapshot", "")).replace("\\", "/").rstrip("/").split("/")[-1] or "unknown"
            settings = Settings()
            run = Run(slug, settings, runs_dir=out_dir, label="s6")
            run.meta["registry_from"] = str(src.relative_to(EVALUATION_DIR))
            try:
                gen = generate(registry, api, date, settings, run)
            finally:
                path = run.close()
            cost = json.loads(path.read_text(encoding="utf-8"))["totals"]["cost_usd"]
            try:
                new = score_files(run.dir / "datasheet.yaml", reference)["overall"]["f1"]
            except Exception:  # noqa: BLE001 - a Datasheet that does not parse scores 0 (D25)
                new = 0.0
            old_file = EVALUATION_DIR / "scores" / from_version / slug / f"{src.name}.json"
            old = json.loads(old_file.read_text(encoding="utf-8"))["overall"]["f1"] if old_file.exists() else None
            old_scores.append(old or 0.0)
            new_scores.append(new)
            print(f"{slug} {src.name}: F1 {old if old is not None else float('nan'):.2f} -> {new:.2f}  "
                  f"(chosen {gen.get('chosen')}, pruned {len(gen.get('pruned') or [])}, valid {gen['valid']}, "
                  f"S6 cost ${cost:.3f})", flush=True)
        if new_scores:
            summary[slug] = {"from": from_version, "old_mean": st.mean(old_scores), "new_mean": st.mean(new_scores),
                             "runs": len(new_scores)}
            print(f"== {slug}: {st.mean(old_scores):.2f} -> {st.mean(new_scores):.2f} over {len(new_scores)} registries",
                  flush=True)
    target = out_dir / __version__ / f"summary_from_{from_version}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    previous = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    previous.update(summary)
    target.write_text(json.dumps(previous, indent=2), encoding="utf-8")


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()                     # ANTHROPIC_API_KEY from .env, as the CLI does
    main(sys.argv[1], sys.argv[2:])
