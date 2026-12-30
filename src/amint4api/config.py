"""Fixed settings of the pipeline. Every run copies them into run.json."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from .control import Control

PACKAGE_DIR = Path(__file__).resolve().parent
PROMPTS_DIR = PACKAGE_DIR / "prompts"
SCHEMAS_DIR = PACKAGE_DIR / "schemas"
# Only for the experiment, which runs from a source checkout. The installed package has neither.
REPO_ROOT = PACKAGE_DIR.parents[1]
EVALUATION_DIR = REPO_ROOT / "evaluation"

# Prices in USD per million tokens. Source: Claude pricing page, checked 2026-12-09.
# Claude Haiku 5.5 has two rates: one for prompts up to 100,000 tokens and one,
# five times higher, for longer prompts.
PRICES = {
    "claude-haiku-5-5": {
        "tier_limit_tokens": 100_000,
        "input": 0.10, "output": 0.50,              # prompt <= 100K tokens
        "input_long": 0.50, "output_long": 2.50,    # prompt > 100K tokens (TODO: verify on the pricing page)
    },
}
WEB_SEARCH_PRICE_PER_SEARCH = 10.0 / 1000      # USD 10 per 1,000 searches (web search tool docs)

SEARCH_TOOLS = ["web_search_20250305", "web_search_20260209"]

DISCOVERY_CATEGORIES = ["pricing", "api_docs", "quotas", "authentication", "rate_limits", "endpoints"]


@dataclass
class LLMSettings:
    model: str = "claude-haiku-5-5"
    effort: str | None = "medium"      # output_config.effort, as in A-MINT (R2b); None = model default
    # Hard cap on thinking + text (Haiku 5.5 thinks by default and thinking counts here; max 128K).
    # 16K truncated S5 and S6. A cap, not a target: calls that end earlier are not affected.
    max_tokens: int = 64_000
    http_timeout_s: float = 600.0
    http_max_retries: int = 2
    # Set on the instance by extract_datasheet(). A ClassVar is not a field, so the key it holds never
    # reaches as_dict() nor run.json.
    control: ClassVar[Control | None] = None


@dataclass
class DiscoverySettings:
    # web_search_20250305: basic search, results go straight into the context.
    # web_search_20260209: dynamic filtering, the model filters the results with code
    #                      execution before they reach the context (decision D7).
    web_search_tool: str = "web_search_20250305"
    max_searches_per_call: int = 8
    max_pause_turns: int = 5
    # Crawl of the seed page and the sitemaps of the official domains (D9).
    crawl: bool = False
    crawl_max_urls: int = 5000
    crawl_batch_size: int = 800
    restrict_to_official_domains: bool = True
    # v2.3.0: S1 runs this many independent passes and keeps the union of their sources, so that
    # the input does not depend on what a single search happened to find.
    passes: int = 3


@dataclass
class GenerationSettings:
    # D36: S6 writes this many Datasheets from the same registry and keeps the central one (the
    # one that agrees most with the others), so that one divergent answer does not decide the run.
    candidates: int = 3


@dataclass
class Settings:
    llm: LLMSettings = field(default_factory=LLMSettings)
    discovery: DiscoverySettings = field(default_factory=DiscoverySettings)
    generation: GenerationSettings = field(default_factory=GenerationSettings)

    def as_dict(self) -> dict:
        return asdict(self)


def api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set (see .env.example).")
    return key
