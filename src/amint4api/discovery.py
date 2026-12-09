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
from .urls import merge_sources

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

    try:
        parsed = extract_json(res.text)
        errs = schema_errors(parsed, schema)
    except ValueError as exc:
        parsed, errs = None, [str(exc)]

    if errs:
        # One repair attempt, without tools: the model only fixes the format.
        out["errors"].extend(errs)
        repair = (
            "The following answer must be one JSON object that follows the schema below, "
            "but it has these errors:\n- " + "\n- ".join(errs[:20]) +
            "\n\nSchema:\n" + json.dumps(schema) +
            "\n\nAnswer to fix:\n" + res.text +
            "\n\nReturn ONLY the corrected JSON object. Do not add or remove URLs."
        )
        try:
            fix = llm.call(repair, stage="S1", agent=f"{agent}:repair", prompt_version=version)
            run.add_call(fix.record)
            parsed = extract_json(fix.text)
            errs = schema_errors(parsed, schema)
            out["repaired"] = True
        except Exception as exc:
            rec = getattr(exc, "call_record", None)
            if rec:
                run.add_call(rec)
            errs = [f"repair failed: {exc}"]
        if errs:
            out["errors"].extend(errs)
            parsed = None
    out["parsed"] = parsed
    return out


def discover(api: dict, settings: Settings, run: Run) -> dict:
    llm = LLMClient(settings.llm)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=len(AGENTS)) as pool:
        results = dict(zip(AGENTS, pool.map(lambda a: run_agent(a, api, settings, llm, run), AGENTS)))
    for agent, r in results.items():
        run.write_json(f"discovery/{agent}.json", r)

    ok = {a: r["parsed"] for a, r in results.items() if r["parsed"]}
    sourcemap = merge_sources(ok, {a: r.get("searched_urls", []) for a, r in results.items()},
                              api.get("domains", []))
    sourcemap = {
        "api": api["slug"],
        "api_name": api["name"],
        "agents_ok": sorted(ok),
        "agents_failed": sorted(set(AGENTS) - set(ok)),
        **sourcemap,
    }
    run.write_json("sourcemap.json", sourcemap)
    run.stage("S1_discovery", time.time() - t0, sources=sourcemap["stats"]["total"],
              agents_failed=sourcemap["agents_failed"])
    return sourcemap
