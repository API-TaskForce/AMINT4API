"""RQ1 scoring: a generated Datasheet against the reference Datasheet of the same API.

Both documents are flattened into sets of elements, block by block, after the same
normalisation; then precision, recall and F1 are computed per block and over all scored blocks
(micro average). Key names are not compared: a quota is identified by what it says (plan, unit,
amount, period), not by how it is named.

Scored blocks
  plans       (plan, price)
  capacity    (plan, unit, value, period)             every quota a plan reaches, at any level
  overage     (plan, unit, price, units covered)
  window      (plan, unit, value, window_type)        only quotas that state a window
  max_power   (plan, endpoint, alias, value, period)  plan rate -> endpoint `*`; alias "" is the
                                                       endpoint level and matches the same rate
                                                       in any alias of that endpoint; named
                                                       aliases are aligned like units
                                                       (`under_review` -> `under_review_reputation`)
                                                       and must match; an alias whose only rate
                                                       equals its endpoint's rate is ignored
  endpoints   (plan, endpoint)                        every path but `*`
  workload    (plan, endpoint, unit, max)             only workloads with a maximum

Not scored: `type` (ill-defined in ACM2YAML 0.3), `extensions`. The `conflicts` blocks are only
counted and reported apart.

Disputed elements: the reference may list, under `scoring.exclude`, patterns of elements that its
own `conflicts` leave open, e.g. `{block: max_power, plan: free, endpoint: v1/bulk}`. An
element that matches every field of a pattern is removed from both sides: neither hit nor miss.
The number removed is reported.

Normalisation (declared in the paper, the same for every API)
  plan      lower case, spaces -> `_`
  unit      lower case, tokens split on `_ - space`, each token singular (trailing `s` removed);
  endpoint  HTTP method and leading `/` removed, lower case; `/*` and `*` -> `*`
  period    SECOND, MIN, HOUR, DAY, WEEK converted to seconds; MONTH and YEAR kept as they are
  numbers   rounded to 4 decimals; `custom`, `unlimited` lower case; null values are not elements
  unit alignment  a generated unit that is not a reference unit is renamed to a reference unit
            when the tokens of one contain the tokens of the other; among those, the one that
            shares most tokens, if it is the only one (`unit_a_verification_credit` ->
            `verification_credit`, not `unit_a`); a tie or an unrelated unit is left as it is.
            Known limitation (2.4.0.dev1): the match works both ways, so a generic generated unit
            (`item`) takes the name of the only reference unit that contains it (`kind_a_item`)
"""
from __future__ import annotations

import re

import yaml

BLOCKS = ("plans", "capacity", "overage", "window", "max_power", "endpoints", "workload")
FIELDS = {"plans": ("plan", "price"), "capacity": ("plan", "unit", "value", "period"),
          "overage": ("plan", "unit", "price", "per"), "window": ("plan", "unit", "value", "window_type"),
          "max_power": ("plan", "endpoint", "alias", "value", "period"), "endpoints": ("plan", "endpoint"),
          "workload": ("plan", "endpoint", "unit", "max")}
NORM = {"plan": lambda v: norm_plan(v), "unit": lambda v: norm_unit(v), "endpoint": lambda v: norm_endpoint(v),
        "value": lambda v: norm_value(v), "price": lambda v: norm_value(v), "per": lambda v: norm_value(v),
        "max": lambda v: norm_value(v), "window_type": lambda v: str(v).lower()}
SECONDS = {"SECOND": 1, "SEC": 1, "MIN": 60, "MINUTE": 60, "HOUR": 3600, "DAY": 86400, "WEEK": 604800}
METHODS = re.compile(r"^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+", re.I)


def norm_plan(p) -> str:
    """Plan names compare without a trailing generic word "plan" ("Free Plan" is "free", D18), and
    any run of characters other than letters and digits is one separator ("AB-1" is "ab_1", D25)."""
    s = re.sub(r"[^a-z0-9]+", "_", str(p).strip().lower()).strip("_")
    return re.sub(r"(?<=.)_plan$", "", s)


def norm_unit(u) -> str | None:
    if u is None:
        return None
    toks = [t for t in re.split(r"[_\-\s]+", str(u).strip().lower()) if t]
    toks = [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in toks]
    return "_".join(toks)


def norm_endpoint(e) -> str:
    e = METHODS.sub("", str(e).strip()).strip().lower().lstrip("/").rstrip("/")
    # a query string and a format suffix are not part of the endpoint (D33, as D26)
    e = re.sub(r"\.(?:json|xml|csv|html?|ya?ml|txt)$", "", e.split("?", 1)[0].split("#", 1)[0]).rstrip("/")
    # the version segment belongs to the base URL: "v3/items/send" is "items/send" (D18)
    # so is an "api" segment before it: "api/v1/items" is "items" (D31)
    e = re.sub(r"^api/(?=v\d)", "", e)
    e = re.sub(r"^v\d+(?:\.\d+)?/", "", e)
    # a path parameter is a placeholder: "{id}", ":id" and "<id>" are the same segment (2.4.0.dev1)
    e = re.sub(r"\{[^}/]*\}|<[^>/]*>|(?<=/):[^/]+|^:[^/]+", "{}", e)
    return "*" if e in ("*", "") else e


def norm_alias(a) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(a).strip().lower()).strip("_")


def norm_period(p) -> tuple | None:
    if not isinstance(p, dict):
        return None
    unit = str(p.get("unit", "")).upper()
    try:
        value = float(p.get("value", 1))
    except (TypeError, ValueError):
        return None
    if unit in SECONDS:
        return ("s", round(value * SECONDS[unit], 4))
    return (unit, round(value, 4))


def norm_value(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 4)
    try:
        return round(float(str(v).replace(",", "")), 4)
    except ValueError:
        s = str(v).strip().lower()
        return s or None


def _refs(v) -> list:
    return v if isinstance(v, list) else [v] if v else []


def flatten(ds: dict) -> dict[str, set]:
    out = {b: set() for b in BLOCKS}
    cap, mp = ds.get("capacity") or {}, ds.get("max_power") or {}

    def add_quota(plan, key):
        q = cap.get(key)
        if not isinstance(q, dict):
            return
        unit, value = norm_unit(q.get("unit")), norm_value(q.get("value"))
        if value is not None:
            out["capacity"].add((plan, unit, value, norm_period(q.get("period"))))
            if q.get("window_type"):
                out["window"].add((plan, unit, value, str(q["window_type"]).lower()))
        oc = q.get("overage_cost")
        if isinstance(oc, dict) and norm_value(oc.get("price")) is not None:
            out["overage"].add((plan, unit, norm_value(oc.get("price")), norm_value(oc.get("value"))))

    def add_rate(plan, endpoint, alias, key):
        r = mp.get(key)
        if isinstance(r, dict) and norm_value(r.get("value")) is not None:
            out["max_power"].add((plan, endpoint, alias, norm_value(r.get("value")), norm_period(r.get("period"))))

    for pname, plan in (ds.get("plans") or {}).items():
        if not isinstance(plan, dict):
            continue
        p = norm_plan(pname)
        price = norm_value(plan.get("price"))
        if price is not None:
            out["plans"].add((p, price))
        for k in _refs(plan.get("quota")):
            add_quota(p, k)
        for k in _refs(plan.get("rate")):
            add_rate(p, "*", "", k)
        for path, ep in (plan.get("endpoints") or {}).items():
            e = norm_endpoint(path)
            if e != "*":
                out["endpoints"].add((p, e))
            if not isinstance(ep, dict):
                continue
            nodes = [("", ep)] + [(norm_alias(k), v) for k, v in ep.items()
                                  if k not in ("quota", "rate", "workload") and isinstance(v, dict)]
            for alias, node in nodes:
                for k in _refs(node.get("quota")):
                    add_quota(p, k)
                for k in _refs(node.get("rate")):
                    add_rate(p, e, alias, k)
                wl = node.get("workload")
                if isinstance(wl, dict) and norm_value(wl.get("max")) is not None:
                    out["workload"].add((p, e, norm_unit(wl.get("unit")), norm_value(wl.get("max"))))
    return out


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def _excluded(block: str, element: tuple, patterns: list[dict]) -> bool:
    named = dict(zip(FIELDS[block], element))
    for p in patterns:
        if p.get("block") != block:
            continue
        if all(k == "block" or (k in named and named[k] == NORM.get(k, lambda x: x)(v)) for k, v in p.items()):
            return True
    return False


UNIT_POS = {"capacity": 1, "overage": 1, "window": 1, "workload": 2}
ALIAS_POS = {"max_power": 2}


def align_units(g: dict[str, set], r: dict[str, set], pos: dict = UNIT_POS) -> dict[str, str]:
    """Also used for alias names (pos=ALIAS_POS); the endpoint level ("") is never renamed."""
    units = lambda side: {e[i] for b, i in pos.items() for e in side[b] if e[i]}  # noqa: E731
    ref_units = units(r)
    mapping = {}
    for u in units(g) - ref_units:
        tu = set(u.split("_"))
        cands = [ru for ru in ref_units if tu >= set(ru.split("_")) or tu <= set(ru.split("_"))]
        overlap = {ru: len(tu & set(ru.split("_"))) for ru in cands}
        best = max(overlap.values(), default=0)
        top = [ru for ru, n in overlap.items() if n == best]
        if len(top) == 1:
            mapping[u] = top[0]
    for b, i in pos.items():
        g[b] = {e[:i] + (mapping.get(e[i], e[i]),) + e[i + 1:] for e in g[b]}
    return mapping


def drop_redundant_aliases(side: set) -> set:
    """An alias exists to state a different limit: an alias whose only rate equals the rate of the
    same endpoint in the same plan says nothing new and is ignored, on both sides."""
    base = {(e[0], e[1], e[3], e[4]) for e in side if e[2] == ""}
    per_alias: dict[tuple, int] = {}
    for e in side:
        per_alias[e[:3]] = per_alias.get(e[:3], 0) + 1
    # Only an alias whose single rate repeats the rate of its own endpoint; an alias with several
    # rates is kept whole. Not compared with `*`: an endpoint's own rate may equal the global one.
    return {e for e in side if e[2] == "" or per_alias[e[:3]] > 1 or (e[0], e[1], e[3], e[4]) not in base}


def match_rates(g: set, r: set) -> tuple[set, set]:
    """Exact matches first; then the endpoint level (alias "") on either side matches the same
    rate in any alias of the same endpoint, because "default rate at the endpoint, exception in
    an alias" and "every state in its own alias" say the same thing. A rate in a named alias
    that is not the reference's alias stays an error. Returns (false positives, false negatives)."""
    fps, fns = set(g - r), set(r - g)
    strip = lambda e: (e[0], e[1], e[3], e[4])  # noqa: E731

    def ordered(xs):
        """Sorted as before; when a value is a number in one element and text ("custom") in another,
        by their text (2.6.0.dev0: the scorer crashed and the run counted as F1 0)."""
        xs = list(xs)
        try:
            return sorted(xs)
        except TypeError:
            return sorted(xs, key=lambda t: tuple(str(i) for i in t))

    for wild_side, other_side in ((fps, fns), (fns, fps)):
        for e in ordered(x for x in wild_side if x[2] == ""):
            match = next((o for o in ordered(other_side) if strip(o) == strip(e)), None)
            if match is not None:
                wild_side.discard(e)
                other_side.discard(match)
    return fps, fns


def align_aliases_by_content(g: dict[str, set], r: dict[str, set]) -> dict[str, str]:
    """An alias name is a label, not a fact (D19): a generated alias whose limits (plan, endpoint,
    value, period) are those of exactly one reference alias takes that alias's name. Aliases
    that share no limit, or match several, keep their names."""
    def content(side):
        out: dict[str, set] = {}
        for e in side["max_power"]:
            if e[2]:
                out.setdefault(e[2], set()).add((e[0], e[1], e[3], e[4]))
        return out
    gc, rc = content(g), content(r)
    mapping = {}
    for name, lim in gc.items():
        if name in rc:
            continue
        cands = [rn for rn, rl in rc.items() if lim & rl and len(lim & rl) / len(lim | rl) >= 0.5]
        if len(cands) == 1:
            mapping[name] = cands[0]
    g["max_power"] = {e[:2] + (mapping.get(e[2], e[2]),) + e[3:] for e in g["max_power"]}
    return mapping


def align_plan_names(generated: dict, reference: dict) -> dict:
    """D38: a final parenthesis that describes a plan ("Name (50 million calls)") is not part of its
    name when the page also writes the name without it: a generated plan whose name, without that
    parenthesis, is a reference plan that no generated plan already names takes that name. A
    parenthesis that tells two plans apart ("Name" and "Name (10 million calls)") is kept, because
    then the name without it is already taken. Returns the renamed plans."""
    gp = (generated.get("plans") or {}) if isinstance(generated, dict) else {}
    rp = {norm_plan(k) for k in ((reference.get("plans") or {}) if isinstance(reference, dict) else {})}
    taken = {norm_plan(k) for k in gp}
    renamed = {}
    for k in list(gp):
        if norm_plan(k) in rp:
            continue
        bare = re.sub(r"\s*\([^()]*\)\s*$", "", str(k)).strip()
        if bare and bare != k and norm_plan(bare) in rp and norm_plan(bare) not in taken:
            renamed[k] = bare
            taken.add(norm_plan(bare))
    if renamed:
        generated = dict(generated)
        generated["plans"] = {renamed.get(k, k): v for k, v in gp.items()}
    return renamed, generated


def score(generated: dict, reference: dict) -> dict:
    plan_map, generated = align_plan_names(generated, reference)
    g, r = flatten(generated), flatten(reference)
    unit_map = align_units(g, r)
    alias_map = align_units(g, r, ALIAS_POS)
    alias_map.update(align_aliases_by_content(g, r))
    g["max_power"], r["max_power"] = drop_redundant_aliases(g["max_power"]), drop_redundant_aliases(r["max_power"])
    patterns = ((reference.get("scoring") or {}).get("exclude")) or []
    removed = 0
    for b in BLOCKS:
        for side in (g, r):
            keep = {e for e in side[b] if not _excluded(b, e, patterns)}
            removed += len(side[b]) - len(keep)
            side[b] = keep
    blocks, tot = {}, [0, 0, 0]
    for b in BLOCKS:
        fps, fns = match_rates(g[b], r[b]) if b == "max_power" else (g[b] - r[b], r[b] - g[b])
        tp, fp, fn = len(g[b]) - len(fps), len(fps), len(fns)
        blocks[b] = {**_prf(tp, fp, fn),
                     "false_positives": sorted(map(str, fps)),
                     "false_negatives": sorted(map(str, fns))}
        tot = [tot[0] + tp, tot[1] + fp, tot[2] + fn]
    return {"overall": _prf(*tot), "blocks": blocks,
            "conflicts": {"generated": len(generated.get("conflicts") or []),
                          "reference": len(reference.get("conflicts") or [])},
            "excluded_as_disputed": removed,
            "units_aligned": unit_map,
            "aliases_aligned": alias_map,
            "plans_aligned": plan_map,
            "not_scored": ["type", "extensions", "scoring.exclude"]}


def score_files(generated_path, reference_path) -> dict:
    load = lambda p: yaml.safe_load(open(p, encoding="utf-8"))  # noqa: E731
    return score(load(generated_path), load(reference_path))


def table(result: dict) -> str:
    fmt = lambda x: "  -  " if x is None else f"{x:.2f}"  # noqa: E731
    rows = [f"{'block':<11}{'TP':>4}{'FP':>4}{'FN':>4}   P     R     F1"]
    for name, s in list(result["blocks"].items()) + [("OVERALL", result["overall"])]:
        rows.append(f"{name:<11}{s['tp']:>4}{s['fp']:>4}{s['fn']:>4}  {fmt(s['precision'])}  "
                    f"{fmt(s['recall'])}  {fmt(s['f1'])}")
    c = result["conflicts"]
    rows.append(f"conflicts (not scored): generated {c['generated']}, reference {c['reference']}; "
                f"elements excluded as disputed: {result.get('excluded_as_disputed', 0)}")
    return "\n".join(rows)
