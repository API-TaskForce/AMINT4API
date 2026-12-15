from amint4api.urls import merge_sources, normalize_url, on_domains


def test_normalize_url():
    assert normalize_url("http://www.MailerSend.com/pricing/") == "https://mailersend.com/pricing"
    assert normalize_url("https://developers.mailersend.com/api/v1/email.html#send-an-email") == \
        "https://developers.mailersend.com/api/v1/email"
    assert normalize_url("https://mailersend.com/pricing?utm_source=x&plan=b&a=1") == \
        "https://mailersend.com/pricing?a=1&plan=b"
    assert normalize_url("https://mailersend.com/") == "https://mailersend.com/"


def test_on_domains():
    assert on_domains("https://developers.mailersend.com/x", ["mailersend.com"])
    assert not on_domains("https://notmailersend.com/x", ["mailersend.com"])


def test_merge_joins_duplicates_and_categories():
    outputs = {
        "core": {"api_name": "M", "sources": [
            {"url": "https://www.mailersend.com/pricing/", "categories": ["pricing", "quotas"],
             "reason": "plans", "confidence": 0.9}]},
        "rate_limits": {"api_name": "M", "sources": [
            {"url": "https://mailersend.com/pricing", "categories": ["rate_limits"],
             "reason": "daily limits", "confidence": 0.6},
            {"url": "https://developers.mailersend.com/general.html#rate-limits",
             "categories": ["rate_limits"], "reason": "429", "confidence": 0.95}]},
    }
    searched = {"core": ["https://www.mailersend.com/pricing"], "rate_limits": []}
    sm = merge_sources(outputs, searched, ["mailersend.com"])
    assert sm["stats"]["total"] == 2
    pricing = next(s for s in sm["sources"] if s["url"] == "https://mailersend.com/pricing")
    assert pricing["categories"] == ["pricing", "quotas", "rate_limits"]
    assert pricing["found_by"] == ["core", "rate_limits"]
    assert pricing["confidence"] == 0.9
    assert pricing["seen_in_search"] is True
    assert sm["stats"]["not_seen_in_search"] == 1
    assert sm["sources"][0]["id"] == "S01"


def test_apis_yaml_domains_follow_the_rule():
    """domains == host of seed_url without 'www.' (no domain chosen by hand)."""
    from urllib.parse import urlsplit

    import yaml

    from amint4api.config import EVALUATION_DIR
    apis = yaml.safe_load((EVALUATION_DIR / "apis.yaml").read_text(encoding="utf-8"))["apis"]
    assert {a["split"] for a in apis} <= {"development", "evaluation", "excluded"}
    assert sum(a["split"] == "development" for a in apis) == 17     # D27 (2026-12-15): 5 email + 5 web search + 5 weather + 2 geocoding
    for a in apis:
        host = urlsplit(a["seed_url"]).hostname.removeprefix("www.")
        assert a["domains"] == [host], a["slug"]


def test_with_www_only_for_bare_two_label_hosts():
    from amint4api.urls import with_www
    assert with_www("https://example.com/a?b=1") == "https://www.example.com/a?b=1"
    assert with_www("https://www.example.com/a") is None
    assert with_www("https://docs.example.com/a") is None
