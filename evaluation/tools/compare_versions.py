"""Mean F1, validity and cost per API of two versions, and what S4b left out in the second one.

    python evaluation/tools/compare_versions.py 2.6.0.dev1 2.7.0 mailersend postmark
"""
from __future__ import annotations

import json
import statistics as st
import sys

from amint4api.config import EVALUATION_DIR


def scores(version: str, slug: str) -> list[dict]:
    folder = EVALUATION_DIR / "scores" / version / slug
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def checks(version: str, slug: str) -> tuple[int, int, int]:
    total = [0, 0, 0]
    for p in (EVALUATION_DIR / "runs" / version / slug).glob("*/run.json"):
        s = json.loads(p.read_text(encoding="utf-8"))["stages"].get("S4b_check")
        if s:
            total = [a + s[k] for a, k in zip(total, ("checked", "rejected", "derived_prices"))]
    return tuple(total)


def main(old: str, new: str, slugs: list[str]) -> None:
    print(f"{'API':<20} {'F1 ' + old:>14} {'F1 ' + new:>14} {'diff':>6}  valid  {'USD old':>8} {'USD new':>8}"
          f"  {'checked':>7} {'rejected':>8} {'derived':>7}")
    means = []
    for slug in slugs:
        a, b = scores(old, slug), scores(new, slug)
        if not a or not b:
            print(f"{slug:<20} missing ({len(a)} and {len(b)} scores)")
            continue
        fa, fb = (st.mean(x["overall"]["f1"] or 0.0 for x in s) for s in (a, b))
        ca, cb = (st.mean(x["cost_usd"] for x in s) for s in (a, b))
        means.append((fa, fb))
        c = checks(new, slug)
        print(f"{slug:<20} {fa:>14.2f} {fb:>14.2f} {fb - fa:>+6.2f}  {sum(x['datasheet_valid'] for x in b)}/{len(b)}"
              f"  {ca:>8.3f} {cb:>8.3f}  {c[0]:>7} {c[1]:>8} {c[2]:>7}")
    if means:
        fa, fb = (st.mean(x) for x in zip(*means))
        print(f"{'mean of ' + str(len(means)) + ' APIs':<20} {fa:>14.3f} {fb:>14.3f} {fb - fa:>+6.3f}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
