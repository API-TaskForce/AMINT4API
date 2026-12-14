"""S1 Discovery: three agents in parallel with web search, then a merge in code."""
from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor

from .config import DISCOVERY_CATEGORIES, PROMPTS_DIR, SCHEMAS_DIR, Settings
from .jsonout import extract_json, schema_errors
from .llm import LLMClient
from .runlog import Run
from .crawl import collect_candidates
from .urls import merge_sources, normalize_url

AGENTS = ["core", "rate_limits", "endpoints"]


def build_prompt(agent: str, api: dict) -> tuple[str, str]:
    """Prompt of one agent and a short hash that identifies its version."""
    body = (PROMPTS_DIR / "discovery" / f"{agent}.md").read_text(encoding="utf-8")
    contract = (PROMPTS_DIR / "discovery" / "_output_contract.md").read_text(encoding="utf-8")
    template = body + "\n\n" + contract
    version = hashlib.sha256(template.encode()).hexdigest()[:12]
    values = {
        "{api_name}": api["name"],
        "{seed_url}": api.get("seed_url") or "none",
        "{domains}": ", ".join(api.get("domains", [])) or "not given",
        "{categories}": ", ".join(DISCOVERY_CATEGORIES),
    }
    prompt = template
    for token, value in values.items():
        prompt = prompt.replace(token, value)
    return prompt, version


def _search_tool(api: dict, settings: Settings) -> dict:
    tool = {
        "type": settings.discovery.web_search_tool,
        "name": "web_search",
        "max_uses": settings.discovery.max_searches_per_call,
    }
    if settings.discovery.restrict_to_official_domains and api.get("domains"):
        tool["allowed_domains"] = api["domains"]
    return tool


def _parse_with_repair(text: str, schema: dict, llm: LLMClient, run: Run, agent: str,
                       version: str, stage: str = "S1") -> tuple[dict | None, list[str], bool]:
    """Parse the JSON answer; if it fails the schema, one repair call without tools."""
    try:
        parsed = extract_json(text)
        errs = schema_errors(parsed, schema)
    except ValueError as exc:
        parsed, errs = None, [str(exc)]
    if not errs:
        return parsed, [], False
    all_errs = list(errs)
    repair = (
        "The following answer must be one JSON object that follows the schema below, "
        "but it has these errors:\n- " + "\n- ".join(errs[:20]) +
        "\n\nSchema:\n" + json.dumps(schema) +
        "\n\nAnswer to fix:\n" + text +
        "\n\nReturn ONLY the corrected JSON object. Do not add or remove URLs."
    )
    try:
        fix = llm.call(repair, stage=stage, agent=f"{agent}:repair", prompt_version=version)
        run.add_call(fix.record)
        parsed = extract_json(fix.text)
        errs = schema_errors(parsed, schema)
    except Exception as exc:
        rec = getattr(exc, "call_record", None)
        if rec:
            run.add_call(rec)
        errs = [f"repair failed: {exc}"]
    if errs:
        return None, all_errs + errs, True
    return parsed, all_errs, True


def run_agent(agent: str, api: dict, settings: Settings, llm: LLMClient, run: Run) -> dict:
    prompt, version = build_prompt(agent, api)
    schema = json.loads((SCHEMAS_DIR / "discovery_output.schema.json").read_text())
    out = {"agent": agent, "prompt_version": version, "parsed": None, "errors": []}
    try:
        res = llm.call(prompt, stage="S1", agent=agent, prompt_version=version,
                       tools=[_search_tool(api, settings)],
                       max_pause_turns=settings.discovery.max_pause_turns)
    except Exception as exc:
        rec = getattr(exc, "call_record", None)
        if rec:
            run.add_call(rec)
        out["errors"].append(f"call failed: {exc}")
        return out
    run.add_call(res.record)
    out.update(raw_text=res.text, search_queries=res.search_queries, searched_urls=res.searched_urls)

    parsed, errs, repaired = _parse_with_repair(res.text, schema, llm, run, agent, version)
    out["errors"].extend(errs)
    out["repaired"] = repaired
    out["parsed"] = parsed
    return out


def run_crawl_agent(api: dict, settings: Settings, llm: LLMClient, run: Run) -> dict:
    """Candidates from the seed page and sitemaps (code), classified by the LLM in batches."""
    t0 = time.time()
    candidates, stats = collect_candidates(api["seed_url"], api.get("domains", []),
                                           max_urls=settings.discovery.crawl_max_urls)
    template = (PROMPTS_DIR / "discovery" / "crawl.md").read_text(encoding="utf-8")
    version = hashlib.sha256(template.encode()).hexdigest()[:12]
    schema = json.loads((SCHEMAS_DIR / "discovery_output.schema.json").read_text())
    out = {"agent": "crawl", "prompt_version": version, "crawl": stats, "parsed": None,
           "errors": [], "searched_urls": candidates}
    allowed = set(candidates)
    sources: list[dict] = []
    size = settings.discovery.crawl_batch_size
    for i in range(0, len(candidates), size):
        batch = candidates[i:i + size]
        prompt = (template.replace("{api_name}", api["name"])
                  .replace("{seed_url}", api.get("seed_url") or "none")
                  .replace("{categories}", ", ".join(DISCOVERY_CATEGORIES))
                  .replace("{url_list}", "\n".join(batch)))
        agent = f"crawl:{i // size + 1}"
        try:
            res = llm.call(prompt, stage="S1", agent=agent, prompt_version=version)
            run.add_call(res.record)
        except Exception as exc:
            rec = getattr(exc, "call_record", None)
            if rec:
                run.add_call(rec)
            out["errors"].append(f"{agent} failed: {exc}")
            continue
        parsed, errs, _ = _parse_with_repair(res.text, schema, llm, run, agent, version)
        out["errors"].extend(f"{agent}: {e}" for e in errs)
        for s in (parsed or {}).get("sources", []):
            if normalize_url(s["url"]) in allowed:      # only URLs that were in the list
                sources.append(s)
            else:
                out["errors"].append(f"{agent}: URL not in the candidate list: {s['url']}")
    out["parsed"] = {"api_name": api["name"], "sources": sources}
    out["crawl"]["selected"] = len(sources)
    out["crawl"]["seconds_total"] = round(time.time() - t0, 3)
    return out


def discover(api: dict, settings: Settings, run: Run, tag: str = "") -> dict:
    llm = LLMClient(settings.llm)
    t0 = time.time()
    agents = AGENTS + (["crawl"] if settings.discovery.crawl else [])

    def work(a: str) -> dict:
        return run_crawl_agent(api, settings, llm, run) if a == "crawl" else run_agent(a, api, settings, llm, run)

    with ThreadPoolExecutor(max_workers=len(agents)) as pool:
        results = dict(zip(agents, pool.map(work, agents)))
    for agent, r in results.items():
        run.write_json(f"discovery{tag}/{agent}.json", r)
    if "crawl" in results:
        stats = results["crawl"]["crawl"]
        run.stage("S1_crawl", stats.get("seconds_total", 0),
                  **{k: v for k, v in stats.items() if k not in ("sitemaps_read", "seconds", "seconds_total")},
                  fetch_seconds=stats.get("seconds"))

    ok = {a: r["parsed"] for a, r in results.items() if r["parsed"]}
    sourcemap = merge_sources(ok, {a: r.get("searched_urls", []) for a, r in results.items()},
                              api.get("domains", []))
    sourcemap = {
        "api": api["slug"],
        "api_name": api["name"],
        "agents_ok": sorted(ok),
        "agents_failed": sorted(set(agents) - set(ok)),
        **sourcemap,
    }
    run.write_json(f"sourcemap{tag}.json", sourcemap)
    run.stage(f"S1_discovery{tag}", time.time() - t0, sources=sourcemap["stats"]["total"],
              agents_failed=sourcemap["agents_failed"])
    return sourcemap


def _url_key(u: str) -> str:
    import re as _re
    return _re.sub(r"^https?://(www\.)?", "", u.strip().lower()).rstrip("/")


def union_sourcemaps(maps: list[dict], names: list[str]) -> dict:
    """One source map with every source of several S1 passes, in order of first appearance."""
    seen: dict[str, dict] = {}
    for m, name in zip(maps, names):
        for s in m["sources"]:
            k = _url_key(s["url"])
            if k not in seen:
                seen[k] = {**s, "found_by_passes": []}
            seen[k]["found_by_passes"].append(name)
    sources = list(seen.values())
    base = {k: v for k, v in maps[0].items() if k not in ("sources", "stats")}
    return {**base, "passes": names, "sources": sources,
            "stats": {"total": len(sources), "per_pass": [len(m["sources"]) for m in maps],
                      "in_every_pass": sum(len(s["found_by_passes"]) == len(maps) for s in sources)}}


def discover_union(api: dict, settings: Settings, run: Run) -> dict:
    """S1 with `passes` independent passes; the union of their sources (v2.3.0)."""
    n = max(1, settings.discovery.passes)
    if n == 1:
        return discover(api, settings, run)
    t0 = time.time()
    maps = [discover(api, settings, run, tag=f"_pass{i + 1}") for i in range(n)]
    sm = union_sourcemaps(maps, [f"pass{i + 1}" for i in range(n)])
    run.write_json("sourcemap.json", sm)
    run.stage("S1_discovery", time.time() - t0, sources=sm["stats"]["total"], passes=n,
              per_pass=sm["stats"]["per_pass"], in_every_pass=sm["stats"]["in_every_pass"])
    return sm
