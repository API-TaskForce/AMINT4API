"""The package holds the prompts, schemas and settings of v2.6.0, unchanged (T008)."""
import hashlib
from importlib.resources import files

from amint4api.config import Settings

# SHA-256 of `git show v2.6.0:<file>`.
V260_FILES = {
    "prompts/discovery/_output_contract.md": "1c003b28c81fad1c5c49120bf4e77cd8b009df5f4628277dd8c38ca5819966b7",
    "prompts/discovery/core.md": "2563f54d8cc63cd5ed9c1e9d7cff8a5d616326eed7232a162655aedb4ad16d09",
    "prompts/discovery/crawl.md": "b2aa6b99b11a23a6a346e14e6a7c28e02f9e09846917106f9cc8cf56d295d30e",
    "prompts/discovery/endpoints.md": "4c2db6b1433a3e3b3dd4e0e9734faf1a6334a7d8056777979d579b1065dd532b",
    "prompts/discovery/rate_limits.md": "4180daf671a36330b38d7ea15056a3c92e8b7f663d94e02343040fefb5155975",
    "prompts/extraction/_common.md": "d5622873f989c055571ca4369923f8527bc6ccbb80180014b9f21807075fee36",
    "prompts/extraction/endpoints.md": "e528fb47292bdbee77ea176ae9b008c3226da187d21dda9c9f0cf0aa2fc470c5",
    "prompts/extraction/pricing.md": "defe7d5e17a1216031719b895f131570124419f82de186b0b77c19b8892921a9",
    "prompts/extraction/quotas.md": "55eb381507d2a54c851450dc45ed94d03a5e3b93e67319f6af32cbdc99e262b3",
    "prompts/extraction/rate_limits.md": "92361f95b3bca6e361dd74ff14a7344bf64b1f1aee4657bf8d02798c54c7c374",
    "prompts/generation/datasheet.md": "7f63e595c42887b1e0781ce9a8a6b1592344834e6114b37da64dbf59d90e3026",
    "prompts/merge/canonicalize.md": "68ad31666696360b46e58c7c7982637a3bd1fc799192528e48a0473162f984d1",
    "prompts/routing/classify.md": "86bd926665b226fdf5269c54df64632d50071f63c5813e06540b21c13347258a",
    "schemas/discovery_output.schema.json": "24cff310fa9316c998f4e855d3307038df033cf540deabd330caeff3ce0f904f",
    "schemas/facts_output.schema.json": "046a40b8843318c57bb623664af35c1537771e57a2fce185a9fb417c4f5d6de7",
    "schemas/routing_output.schema.json": "ef5818d474e9a2982553df1ec390ce57622364061e3dc2b6f7a20366ba6f8ac1",
}
V260_SETTINGS = {'llm': {'model': 'claude-haiku-5-5',
         'effort': 'medium',
         'max_tokens': 64000,
         'http_timeout_s': 600.0,
         'http_max_retries': 2},
 'discovery': {'web_search_tool': 'web_search_20250305',
               'max_searches_per_call': 8,
               'max_pause_turns': 5,
               'crawl': False,
               'crawl_max_urls': 5000,
               'crawl_batch_size': 800,
               'restrict_to_official_domains': True,
               'passes': 3},
 'generation': {'candidates': 3}}


def _package_files() -> dict[str, str]:
    found = {}

    def walk(folder, prefix):
        for f in folder.iterdir():
            if f.is_dir():
                walk(f, f"{prefix}{f.name}/")
            elif f.name.endswith((".md", ".json")):
                found[prefix + f.name] = hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    for name in ("prompts", "schemas"):
        walk(files("amint4api") / name, f"{name}/")
    return found


def test_prompts_and_schemas_are_those_of_v260():
    assert _package_files() == V260_FILES


def test_settings_are_those_of_v260():
    assert Settings().as_dict() == V260_SETTINGS
