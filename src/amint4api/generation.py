"""S6 Generation: the LLM writes the Datasheet from the registry; code validates it and sends the
errors back, up to `max_fixes` times (as in A-MINT). Every value carries the ids of its facts.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import yaml

from .config import PROMPTS_DIR, Settings
from .extraction import is_volume_name
from .llm import LLMClient
from .runlog import Run
from .score import METHODS, norm_endpoint, norm_period, norm_plan, norm_unit, norm_value

TYPES = {"full_saas", "partial_saas", "api_first"}
PERIOD_UNITS = {"SECOND", "MIN", "MINUTE", "HOUR", "DAY", "WEEK", "MONTH", "YEAR"}
WINDOWS = {"rolling", "fixed_utc_midnight", "fixed_billing_cycle"}
YAML_BLOCK = re.compile(r"```(?:yaml|yml)?\s*\n(.*?)```", re.S)


def compact_facts(registry: dict) -> str:
    lines = []
    for f in registry["facts"]:
        item = {k: f[k] for k in ("id", "kind", "plan", "endpoint", "context", "metric", "period",
                                  "per", "currency", "window_type", "window_conflict", "conflict")
                if f.get(k) not in (None, False)}
        item["values"] = [{**{k: v[k] for k in ("value", "min", "max") if v.get(k) is not None},
                           "pages": len(v["pages"])} for v in f["values"]]
        if f["conflict"]:
            item["chosen"] = f.get("chosen")
            if f.get("plan_sizes"):
                item["plan_sizes"] = f["plan_sizes"]
            if f.get("metric_split"):
                item["metric_split"] = True
                for out, v in zip(item["values"], f["values"]):
                    out["metric_as_written"] = v.get("metric_as_written")
        item["quote"] = f["evidence"][0]["quote"][:160]
        lines.append(json.dumps(item, ensure_ascii=False))
    return "\n".join(lines)


def extract_yaml(text: str) -> str:
    m = YAML_BLOCK.findall(text)
    if m:
        return m[-1].strip()
    # No closing fence (cut answer): drop the opening fence so the parser sees only YAML.
    return re.sub(r"^.*?```(?:yaml|yml)?\s*\n", "", text, count=1, flags=re.S).strip()


def _refs(v) -> list[str]:
    return v if isinstance(v, list) else [v] if v else []


def _numbers(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _numbers(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _numbers(v, f"{path}[{i}]")
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        yield path, float(node)


def validate(text: str, registry: dict) -> tuple[dict | None, list[str], list[str]]:
    """(parsed datasheet, errors, warnings)."""
    try:
        ds = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, [f"YAML does not parse: {exc}"], []
    if not isinstance(ds, dict):
        return None, ["the document is not a mapping"], []
    errors, warnings = [], []
    for field in ("associated_saas", "type", "url", "syntax_version", "date", "currency", "consumption_units"):
        if field not in ds:
            errors.append(f"missing header field `{field}`")
    if ds.get("type") not in TYPES:
        errors.append(f"`type` must be one of {sorted(TYPES)}")
    units = set(ds.get("consumption_units") or [])
    cap, mp, plans = ds.get("capacity") or {}, ds.get("max_power") or {}, ds.get("plans") or {}

    for block, prefix in ((cap, "quota_"), (mp, "rate_")):
        for key, q in block.items():
            if not key.startswith(prefix):
                errors.append(f"`{key}` must start with `{prefix}`")
            if re.search(r"\d", key):
                errors.append(f"`{key}` has numbers in its name")
            if not isinstance(q, dict) or "value" not in q:
                errors.append(f"`{key}` has no value")
                continue
            if q.get("unit") not in units:
                errors.append(f"`{key}` uses unit `{q.get('unit')}`, not declared in consumption_units")
            per = q.get("period")
            if not isinstance(per, dict) or str(per.get("unit", "")).upper() not in PERIOD_UNITS:
                errors.append(f"`{key}` needs period {{value, unit}} with a valid unit")
            if "window_type" in q and q["window_type"] not in WINDOWS:
                errors.append(f"`{key}` has an invalid window_type")

    def check_refs(where: str, node: dict):
        for r in _refs(node.get("quota")):
            if r not in cap:
                errors.append(f"{where}: quota `{r}` is not defined in capacity")
        for r in _refs(node.get("rate")):
            if r not in mp:
                errors.append(f"{where}: rate `{r}` is not defined in max_power")

    for pname, plan in plans.items():
        if not isinstance(plan, dict) or "price" not in plan:
            errors.append(f"plan `{pname}` has no price")
            continue
        check_refs(f"plan `{pname}`", plan)
        for path, ep in (plan.get("endpoints") or {}).items():
            if not isinstance(ep, dict):
                continue
            check_refs(f"plan `{pname}` endpoint `{path}`", ep)
            wl = ep.get("workload")
            if isinstance(wl, dict) and wl.get("unit") not in units:
                errors.append(f"plan `{pname}` endpoint `{path}`: workload unit `{wl.get('unit')}` not declared")
            for alias, sub in ep.items():
                if alias not in ("quota", "rate", "workload") and isinstance(sub, dict):
                    check_refs(f"plan `{pname}` endpoint `{path}` alias `{alias}`", sub)

    conflict_ids = {f["id"] for f in registry["facts"] if f["conflict"] or f.get("window_conflict")}
    conflicts_text = yaml.safe_dump(ds.get("conflicts") or [], allow_unicode=True)
    missing = sorted(i for i in conflict_ids if i not in conflicts_text)
    if missing:
        errors.append(f"facts with conflicting values not in `conflicts`: {', '.join(missing)}")

    known = set()
    for f in registry["facts"]:
        for v in f["values"]:
            for k in ("value", "min", "max"):
                if isinstance(v.get(k), (int, float)):
                    known.add(float(v[k]))
        for k in ("per",):
            if isinstance(f.get(k), (int, float)):
                known.add(float(f[k]))
        if f.get("period") and isinstance(f["period"].get("value"), (int, float)):
            known.add(float(f["period"]["value"]))
    errors += placement_errors(ds, registry)
    errors += coverage_errors(text, registry)
    errors += free_plan_errors(ds, registry)
    errors += duplicate_free_plan_errors(ds, registry)
    errors += unlimited_errors(ds)
    errors += volume_plan_errors(ds)
    core = {"capacity": cap, "max_power": mp, "plans": plans}
    untraceable = sorted({f"{p} = {n:g}" for p, n in _numbers(core) if n not in known and n not in (0.0, 1.0)})
    if untraceable:
        warnings.append("numbers not found in any fact (derived or invented): " + "; ".join(untraceable[:40]))
    return ds, errors, warnings


COVERED_KINDS = {"plan_price", "overage_price", "usage_price", "quota", "rate"}
FACT_ID = re.compile(r"\bF\d{3,}\b")


def coverage_errors(text: str, registry: dict) -> list[str]:
    """Every price, overage, quota and rate fact must be used somewhere in the Datasheet (its id
    cited after a value, in `conflicts` or in `extensions`), so that a fact of a secondary unit or
    without a plan is not dropped silently (decision D16, iteration 1)."""
    cited = set(FACT_ID.findall(text))
    missing = sorted(f["id"] for f in registry["facts"] if f.get("kind") in COVERED_KINDS and f["id"] not in cited)
    if not missing:
        return []
    return ["facts not used anywhere in the Datasheet: " + ", ".join(missing) + ". Put each where it belongs "
            "(capacity, max_power, plans or an endpoint alias, in every plan it applies to) and cite its id; "
            "only if the structure cannot hold it, put it in `extensions` with its id"]


def volume_plan_errors(ds: dict) -> list[str]:
    """A plan named only by a volume ("the 50,000 plan") is a size of the plans, not a plan
    (decision D16, iteration 3)."""
    errors = []
    names = list(ds.get("plans") or {})
    for name in names:
        if is_volume_name(name, names):
            errors.append(f"plan `{name}` is named by a volume: a volume is a size of the plans, not a plan. "
                          "Keep only the plans the facts name; give each its price and quota at its smallest "
                          "size, and put the prices of the other volumes in `extensions`")
    return errors


def unlimited_errors(ds: dict) -> list[str]:
    """No limit is not a limit (v2.3.0): `unlimited` does not go in capacity or max_power."""
    out = []
    for block in ("capacity", "max_power"):
        for key, q in (ds.get(block) or {}).items():
            if isinstance(q, dict) and str(q.get("value")).strip().lower() == "unlimited":
                out.append(f"`{key}` has value `unlimited`: a statement that there is no limit is not a limit; "
                           "remove it from `{block}` (and its references) and put it in `extensions`".replace("{block}", block))
    return out


def duplicate_free_plan_errors(ds: dict, registry: dict) -> list[str]:
    """Two plans with price 0 and the same allowances are one plan under two names (decision D16,
    stability): keep the name of the plan vocabulary (the pricing page)."""
    cap = ds.get("capacity") or {}
    free = {}
    for name, p in (ds.get("plans") or {}).items():
        if not isinstance(p, dict) or norm_value(p.get("price")) != 0.0:
            continue
        quotas = frozenset((norm_value((cap.get(q) or {}).get("value")), (cap.get(q) or {}).get("unit"),
                            norm_period((cap.get(q) or {}).get("period"))) for q in _refs(p.get("quota")))
        free.setdefault(quotas, []).append(name)
    order = {norm_plan(v): i for i, v in enumerate(registry.get("plans") or [])}   # pricing page first
    errors = []
    for quotas, names in free.items():
        if len(names) > 1 and quotas:
            keep = sorted(names, key=lambda n: order.get(norm_plan(n), len(order)))
            errors.append(f"plans {', '.join(f'`{n}`' for n in names)} are one plan (price 0, same allowances): "
                          f"keep only `{keep[0]}` and drop the others")
    return errors


def free_plan_errors(ds: dict, registry: dict) -> list[str]:
    """A plan that the facts call free and give an allowance to is a plan of the Datasheet, even when
    no fact states its price (decision D16, iteration 2)."""
    plans = {norm_plan(k) for k in (ds.get("plans") or {})}
    # a plan of price 0 under another name is the free plan of the Datasheet (2.4.0.dev1)
    if any(isinstance(v, dict) and norm_value(v.get("price")) == 0 for v in (ds.get("plans") or {}).values()):
        return []
    named = {}
    for f in registry["facts"]:
        p = norm_plan(f.get("plan") or "")
        if f.get("kind") in ("quota", "rate") and "free" in p.split("_") and not f.get("context"):
            named.setdefault(p, []).append(f["id"])
    return [f"plan `{p}` has allowances ({', '.join(ids)}) but is not in `plans`: add it with price 0 and "
            "reference its quotas and rates" for p, ids in sorted(named.items())
            if not any(p in q or q in p for q in plans)]


CONTAINER_WORDS = {"object", "item", "record", "entry", "batch", "list", "element", "field",
                   "destination", "target"}


def _tokens(metric) -> set[str]:
    return set((norm_unit(metric) or "").split("_")) - {"per", "request", "in", ""}


def _fact_value(f: dict):
    """The value a fact contributes: its only value, or the chosen one; None if open."""
    if not f["conflict"]:
        return norm_value(f["values"][0].get("value"))
    ch = f.get("chosen")
    return norm_value(ch.get("value")) if ch else None


def _fact_paths(f: dict) -> list[str]:
    ep = f.get("endpoint") or ""
    if not ep or ep.startswith("CHANNEL:"):
        return []
    if ep == "ALL" or ep.startswith("ALL_EXCEPT"):
        return ["*"]
    # a description of a scope in prose ("the list routes under x/y") is not a path (2.4.0.dev1)
    return [norm_endpoint(p) for p in ep.split(" + ") if "/" in p and not re.search(r"\s", METHODS.sub("", p.strip()))]


def placement_errors(ds: dict, registry: dict) -> list[str]:
    """Checks that facts a Datasheet must hold are where they belong, not only cited in a
    description or in `extensions`. Only facts with no context and an agreed value are checked."""
    mp = ds.get("max_power") or {}
    plans = {norm_plan(k): v for k, v in (ds.get("plans") or {}).items() if isinstance(v, dict)}
    # endpoint view per plan: path -> (rates as (value, period), workloads)
    view = {}
    for p, plan in plans.items():
        eps = {}
        plan_rates = {(norm_value(mp[k].get("value")), norm_period(mp[k].get("period")))
                      for k in _refs(plan.get("rate")) if isinstance(mp.get(k), dict)}
        for path, ep in (plan.get("endpoints") or {}).items():
            if not isinstance(ep, dict):
                continue
            nodes = [ep] + [v for k, v in ep.items() if k not in ("quota", "rate", "workload") and isinstance(v, dict)]
            rates = {(norm_value(mp[k].get("value")), norm_period(mp[k].get("period")))
                     for n in nodes for k in _refs(n.get("rate")) if isinstance(mp.get(k), dict)}
            wls = [n["workload"] for n in nodes if isinstance(n.get("workload"), dict)]
            eps[norm_endpoint(path)] = (rates, wls)
        eps.setdefault("*", (set(), []))
        eps["*"] = (eps["*"][0] | plan_rates, eps["*"][1])
        view[p] = eps
    errors = []
    for f in registry["facts"]:
        if f.get("context") or f.get("kind") not in ("rate", "request_limit"):
            continue
        value, paths = _fact_value(f), _fact_paths(f)
        if value is None or not paths or not isinstance(value, float):
            continue
        scope = [norm_plan(f["plan"])] if f.get("plan") and norm_plan(f["plan"]) in view else list(view)
        if f["kind"] == "rate":
            period = norm_period(f.get("period"))
            for path in paths:
                # A fact about this endpoint alone, or about this plan, is more specific: a fact
                # that names several endpoints, or no plan, does not override it.
                specific = [g for g in registry["facts"] if g is not f and g.get("kind") == "rate"
                            and not g.get("context") and path in _fact_paths(g)
                            and (len(_fact_paths(g)) < len(paths) or (g.get("plan") and not f.get("plan")))]
                if specific:
                    continue
                if not any(path in view[p] and (value, period) in view[p][path][0] for p in scope):
                    errors.append(f"rate {f['id']} ({value:g} {f.get('metric')} per {f['period']['value']} "
                                  f"{f['period']['unit']}, {f['endpoint']}) is not modelled: no plan has `{path}` "
                                  f"with that rate in `max_power` (it is only cited elsewhere)")
        else:  # a stated total in the consumed unit must be the workload max
            toks = _tokens(f.get("metric"))
            if not toks or toks & CONTAINER_WORDS:
                continue
            # A fact of a plan wins over a fact without plan for that plan.
            if not f.get("plan"):
                scope = [p for p in scope if not any(
                    g is not f and g.get("kind") == "request_limit" and not g.get("context")
                    and g.get("plan") and norm_plan(g["plan"]) == p and _tokens(g.get("metric")) == toks
                    and set(_fact_paths(g)) & set(paths) for g in registry["facts"])]
            for p in scope:
                for path in paths:
                    for wl in (view[p].get(path, (set(), []))[1]):
                        if _tokens(wl.get("unit")) == toks and norm_value(wl.get("max")) != value:
                            errors.append(f"{f['id']} states that one request to `{path}` can consume {value:g} "
                                          f"{wl.get('unit')}: plan `{p}` must have `max: {value:g}` in that workload")
    # a workload max taken from a count of containers or destinations, not of the consumed unit
    for p, eps in view.items():
        for path, (_, wls) in eps.items():
            for wl in wls:
                mx = norm_value(wl.get("max"))
                if not isinstance(mx, float) or mx <= 1:
                    continue
                same = [f for f in registry["facts"] if f.get("kind") == "request_limit" and path in _fact_paths(f)
                        and _fact_value(f) == mx]
                if same and all(_tokens(f.get("metric")) & CONTAINER_WORDS
                                or not _tokens(f.get("metric")) & _tokens(wl.get("unit")) for f in same):
                    ids = ", ".join(f["id"] for f in same)
                    errors.append(f"plan `{p}`, `{path}`: workload `max: {mx:g}` {wl.get('unit')} comes from {ids}, "
                                  f"which counts {same[0].get('metric')}, not {wl.get('unit')}; use a total stated in "
                                  f"{wl.get('unit')} or `max: null`")
    return sorted(set(errors))


# D34: a Datasheet longer than the output limit is written again in a compact form, with the same
# content: no `description` in workloads, YAML comments with fact ids only, every endpoint on one line.
COMPACT = ("\n\n## OUTPUT SIZE\n\nA previous answer to this request was cut at the output limit. Write the "
           "same Datasheet in a compact form: no `description` fields, comments with the fact ids only, each "
           "endpoint on one line, and `extensions` as short lists of fact ids grouped by topic. Leave out "
           "nothing that belongs in `capacity`, `max_power`, `plans` or `conflicts`.")


# D35: a rate or quota of one endpoint whose context says the endpoint is not generally available
# (beta, private, preview, waitlist, on request) is not a limit of the plans: it is left out of the
# facts S6 models, in code, so that the prompt of S6 stays as in 2.5.0.dev1.
RESTRICTED = re.compile(r"(?:^|[_\s-])(?:beta|private|preview|alpha|waitlist|invite(?:_only)?)(?:$|[_\s-])"
                        r"|early[_\s-]access|on[_\s-]request|selected[_\s-]customers", re.I)


def restricted_facts(registry: dict) -> list[str]:
    return [f["id"] for f in registry["facts"]
            if f.get("kind") in ("rate", "quota") and f.get("endpoint")
            and not str(f["endpoint"]).startswith("ALL") and RESTRICTED.search(str(f.get("context") or ""))]


def _generate_one(registry: dict, api: dict, date: str, settings: Settings, run: Run, max_fixes: int = 5,
                  tag: str = "") -> dict:
    left_out = set(restricted_facts(registry))
    if left_out:
        registry = {**registry, "facts": [f for f in registry["facts"] if f["id"] not in left_out]}
    template = (PROMPTS_DIR / "generation" / "datasheet.md").read_text(encoding="utf-8")
    version = hashlib.sha256(template.encode()).hexdigest()[:12]
    prompt = (template.replace("{api_name}", api["name"]).replace("{seed_url}", api.get("seed_url") or "")
              .replace("{date}", date).replace("{facts}", compact_facts(registry)))
    llm = LLMClient(settings.llm)
    t0 = time.time()
    res = llm.call(prompt, stage="S6", agent="generate", prompt_version=version)
    run.add_call(res.record)
    text = extract_yaml(res.text)
    history = []
    ds, errors, warnings = validate(text, registry)
    truncated = res.record.stop_reason == "max_tokens"
    if truncated:  # D34: one fresh attempt in the compact form before giving up
        history.append({"attempt": "cut", "errors": ["answer cut at max_tokens"], "warnings": warnings})
        res = llm.call(prompt + COMPACT, stage="S6", agent="generate:compact", prompt_version=version)
        run.add_call(res.record)
        text = extract_yaml(res.text)
        ds, errors, warnings = validate(text, registry)
        truncated = res.record.stop_reason == "max_tokens"
    for attempt in range(1, max_fixes + 1):
        if truncated:  # a cut answer cannot be fixed by asking again with the same limit
            errors = ["answer cut at max_tokens"] + errors
        history.append({"attempt": attempt - 1, "errors": errors, "warnings": warnings})
        if not errors or truncated:
            break
        fix = (prompt + "\n\n## YOUR PREVIOUS ANSWER\n\n```yaml\n" + text + "\n```\n\n## ERRORS TO FIX\n\n- "
               + "\n- ".join(errors) + "\n\nReturn the whole corrected YAML document, in one ```yaml code block.")
        res = llm.call(fix, stage="S6", agent=f"fix:{attempt}", prompt_version=version)
        run.add_call(res.record)
        text = extract_yaml(res.text)
        ds, errors, warnings = validate(text, registry)
        truncated = res.record.stop_reason == "max_tokens"
    else:
        if truncated:
            errors = ["answer cut at max_tokens"] + errors
        history.append({"attempt": max_fixes, "errors": errors, "warnings": warnings})
    (run.dir / f"datasheet{tag}.yaml").write_text(text + "\n", encoding="utf-8")
    result = {"valid": ds is not None and not errors,
              "fix_attempts": sum(isinstance(h["attempt"], int) for h in history) - 1,
              "compact_retry": any(h["attempt"] == "cut" for h in history),
              "restricted_left_out": sorted(left_out),
              "errors": errors, "warnings": warnings, "history": history}
    run.write_json(f"validation{tag}.json", result)
    result["text"] = text
    result["seconds"] = time.time() - t0
    return result


REQUEST_UNITS = {"request", "call", "api_call", "api_request", "query"}
PRUNE_KINDS = {"request_consumption", "usage_price", "overage_price", "quota", "rate", "burst"}


def _workload_units(ep) -> set[str]:
    out = set()
    if isinstance(ep, dict):
        for x in [ep] + [y for y in ep.values() if isinstance(y, dict)]:
            w = x.get("workload")
            if isinstance(w, dict) and w.get("unit"):
                out.add(norm_unit(w["unit"]))
    return out


def _own_limit(ep, plan_quota) -> bool:
    if not isinstance(ep, dict):
        return False
    for x in [ep] + [y for y in ep.values() if isinstance(y, dict)]:
        if x.get("rate") or (x.get("quota") and x.get("quota") != plan_quota):
            return True
    return False


def prune_endpoints(ds: dict, registry: dict) -> list[str]:
    """D36, convention C1 in code: in a plan that sells a unit other than requests, an endpoint
    that only spends requests (no fact gives it a price, a consumption, a quota or a rate, and the
    Datasheet gives it no workload in a sold unit and no limit of its own) is not listed: the
    general request quota and rate stay under `/*`. Returns the removed `plan: path` pairs."""
    tied = {norm_endpoint(f["endpoint"]) for f in registry["facts"]
            if f.get("kind") in PRUNE_KINDS and f.get("endpoint")
            and not str(f["endpoint"]).startswith(("ALL", "CHANNEL"))
            and not RESTRICTED.search(str(f.get("context") or ""))}
    removed = []
    for name, plan in (ds.get("plans") or {}).items():
        eps = plan.get("endpoints") if isinstance(plan, dict) else None
        if not isinstance(eps, dict):
            continue
        sold = set().union(*[_workload_units(ep) for k, ep in eps.items() if norm_endpoint(k) in tied])
        if not sold - REQUEST_UNITS:          # the plan sells requests: every operation spends them
            continue
        for k in list(eps):
            if (norm_endpoint(k) == "*" or norm_endpoint(k) in tied or _workload_units(eps[k]) - REQUEST_UNITS
                    or _own_limit(eps[k], plan.get("quota"))):
                continue
            del eps[k]
            removed.append(f"{name}: {k}")
    return removed


def _url_key(u) -> str:
    return re.sub(r"^https?://(www\.)?", "", str(u or "")).rstrip("/").lower()


def one_negotiated_plan(ds: dict, registry: dict, seed_url: str | None) -> list[str]:
    """D37: an API has one offer with a negotiated price; plans written with price `custom` under
    several names (the pricing page and the documentation name it differently) are that offer. The
    one named on the pricing page (the seed) is kept, then the one with more facts; the others are
    removed. Returns their names."""
    plans = ds.get("plans") or {}
    names = [k for k, v in plans.items() if isinstance(v, dict) and str(v.get("price")).strip().lower() == "custom"]
    if len(names) < 2:
        return []
    from .extraction import plan_key
    seed = _url_key(seed_url)

    def weight(k):
        fs = [f for f in registry["facts"] if plan_key(f.get("plan")) == plan_key(k)]
        on_seed = sum(any(_url_key(e.get("url")) == seed for e in f.get("evidence") or []) for f in fs)
        return (on_seed, len(fs), -names.index(k))

    keep = max(names, key=weight)
    gone = [k for k in names if k != keep]
    for k in gone:
        del plans[k]
    return gone


def _agreement(a: dict, b: dict) -> float:
    from .score import score  # late import: score imports nothing from here, but keep S6 light
    return score(a, b)["overall"]["f1"] or 0.0


def generate(registry: dict, api: dict, date: str, settings: Settings, run: Run, max_fixes: int = 5) -> dict:
    """S6: `settings.generation.candidates` Datasheets from the same registry (D36), each pruned
    (C1 in code), and the central one kept: valid candidates first, then the one with the highest
    mean agreement (F1 of the scorer, one candidate against the other) with the rest."""
    t0 = time.time()
    n = max(1, getattr(getattr(settings, "generation", None), "candidates", 1))
    cands = []
    for k in range(1, n + 1):
        res = _generate_one(registry, api, date, settings, run, max_fixes, tag=f".c{k}" if n > 1 else "")
        try:
            ds = yaml.safe_load(res["text"])
        except yaml.YAMLError:
            ds = None
        removed = prune_endpoints(ds, registry) if isinstance(ds, dict) else []
        removed += [f"plan {k}" for k in (one_negotiated_plan(ds, registry, api.get("seed_url"))
                                          if isinstance(ds, dict) else [])]
        cands.append({"k": k, "res": res, "ds": ds if isinstance(ds, dict) else None, "pruned": removed})
    good = [c for c in cands if c["res"]["valid"] and c["ds"]] or [c for c in cands if c["ds"]] or cands
    for c in good:
        c["agreement"] = (sum(_agreement(c["ds"], o["ds"]) for o in good if o is not c and c["ds"] and o["ds"])
                          / max(1, len(good) - 1)) if c["ds"] else 0.0
    best = max(good, key=lambda c: (c.get("agreement", 0.0), -c["k"]))
    text = best["res"]["text"]
    if best["pruned"] and best["ds"]:
        text = yaml.safe_dump(best["ds"], sort_keys=False, allow_unicode=True, width=200)
    (run.dir / "datasheet.yaml").write_text(text + "\n", encoding="utf-8")
    result = {k: v for k, v in best["res"].items() if k not in ("text", "seconds")}
    result.update(chosen=best["k"], pruned=best["pruned"],
                  candidates=[{"k": c["k"], "valid": c["res"]["valid"], "agreement": c.get("agreement"),
                               "pruned": len(c["pruned"]), "compact_retry": c["res"].get("compact_retry")}
                              for c in cands])
    run.write_json("validation.json", result)
    run.stage("S6_generation", time.time() - t0, valid=result["valid"], fix_attempts=result["fix_attempts"],
              candidates=n, chosen=best["k"])
    return result
