"""Record a case of the equivalence test.

    python tests/equivalence/record.py synthetic              free, no network
    python tests/equivalence/record.py geocodify --paid       real pages and model: it costs money

Cases are recorded once, with the unmodified v2.6.0 (tag `v2.6.0`, plus this folder). Recording a
case again with a newer version would hide the differences that the test must find.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))

import recording                     # noqa: E402
import synthetic                     # noqa: E402

from amint4api import __version__    # noqa: E402
from amint4api.config import api_key    # noqa: E402

CASES = Path(__file__).resolve().parent / "cases"
# As in evaluation/apis.yaml of the paper. It was added there after the tag v2.6.0.
REAL = {"geocodify": {"slug": "geocodify", "name": "Geocodify", "seed_url": "https://geocodify.com/pricing",
                      "domains": ["geocodify.com"]}}


def main() -> None:
    p = argparse.ArgumentParser(description="Record a case of the equivalence test")
    p.add_argument("case", choices=["synthetic", *REAL])
    p.add_argument("--paid", action="store_true", help="accept the cost of a real extraction")
    args = p.parse_args()
    if __version__ != "2.6.0":
        sys.exit(f"Cases are recorded with 2.6.0, and this is {__version__}.")
    out = CASES / args.case
    if args.case == "synthetic":
        with recording.replaced(*synthetic.replacements()):
            expected = recording.record(out, synthetic.API, synthetic.DATE)
    else:
        if not args.paid:
            sys.exit("A real case costs money. Add --paid to accept it.")
        if out.exists():
            sys.exit(f"{out} already exists.")
        api = REAL[args.case]
        load_dotenv()
        key = api_key()
        expected = recording.record(out, api, datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        for f in out.glob("*.gz"):
            if key in json.dumps(recording.read_gz(f)):
                f.unlink()
                sys.exit(f"The API key was in {f.name}: file deleted.")
    totals = expected["run/run.json"]["totals"]
    print(f"Case: {out}\nCalls: {totals['calls']}  cost: ${totals['cost_usd']:.4f}  "
          f"valid: {expected['run/validation.json']['valid']}")


if __name__ == "__main__":
    main()
