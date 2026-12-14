"""Score every S1-S6 run of an API, including those whose Datasheet failed the S6 validator
(evaluation tooling, decision of 2026-12-10). Each score file records `datasheet_valid` and the
validator errors, so validity is reported apart from RQ1.

    python evaluation/tools/score_all.py mailgun 2.1.0
"""
from __future__ import annotations

import json
import statistics as st
import sys

from amint4api.config import EVALUATION_DIR
from amint4api.score import BLOCKS, score_files, table


def _s1(run_dir, meta: dict, key: str) -> float:
    """S1 cost or time of a run: its own discovery, or the S1 runs it reused (--reuse-discovery,
    --discovery-from A,B,C), read from their run.json; 0 when neither is recorded."""
    own = meta.get("discovery_" + key)
    if own is not None:
        return own
    total = 0.0
    for name in filter(None, (meta.get("discovery_reused_from") or "").split(",")):
        rj = run_dir.parent / name / "run.json"
        if rj.exists():
            total += json.loads(rj.read_text(encoding="utf-8"))["totals"][key]
    return total


def main(slug: str, version: str) -> None:
    reference = EVALUATION_DIR / "references" / slug / "datasheet.yaml"
    runs = sorted(d for d in (EVALUATION_DIR / "runs" / version / slug).glob("*")
                  if (d / "datasheet.yaml").exists())
    f1 = []
    for d in runs:
        try:
            result = score_files(d / "datasheet.yaml", reference)
        except Exception as exc:   # a Datasheet that does not parse is an empty answer: F1 0 (D25)
            blocks = {b: {"tp": 0, "fp": 0, "fn": 0, "precision": None, "recall": 0.0, "f1": 0.0} for b in BLOCKS}
            result = {"overall": {"tp": 0, "fp": 0, "fn": 0, "precision": 0.0, "recall": 0.0, "f1": 0.0},
                      "blocks": blocks, "conflicts": {"generated": 0, "reference": 0},
                      "parse_error": str(exc).splitlines()[0]}
        val = json.loads((d / "validation.json").read_text(encoding="utf-8"))
        meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
        result.update(generated=str(d.relative_to(EVALUATION_DIR)),
                      reference=str(reference.relative_to(EVALUATION_DIR)),
                      datasheet_valid=val["valid"], validator_errors=val["errors"],
                      cost_usd=round(meta["totals"]["cost_usd"] + _s1(d, meta, "cost_usd"), 4),
                      seconds=round(meta["totals"]["seconds"] + _s1(d, meta, "seconds"), 1))
        out = EVALUATION_DIR / "scores" / version / slug / f"{d.name}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        o = result["overall"]
        f1.append(o["f1"])
        print(f"{d.name}  valid={val['valid']}  P {o['precision']:.2f} R {o['recall']:.2f} F1 {o['f1']:.2f}  "
              f"${result['cost_usd']:.3f}  {result['seconds'] / 60:.1f} min")
        print(table(result))
    if len(f1) > 1:
        print(f"F1 {st.mean(f1):.2f} +/- {st.stdev(f1):.2f} over {len(f1)} runs")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
