"""Official domain of an API from its URL (T009)."""
import pytest

from amint4api.domains import official_domain

# The 21 APIs of the paper: the URL and the official domain used in the experiment.
PAPER = {
    "https://www.mailersend.com/pricing": "mailersend.com",
    "https://postmarkapp.com/pricing": "postmarkapp.com",
    "https://www.smtp2go.com/pricing/": "smtp2go.com",
    "https://lettermint.co/pricing": "lettermint.co",
    "https://emailit.com/pricing/": "emailit.com",
    "https://www.tavily.com/pricing": "tavily.com",
    "https://www.linkup.so/pricing": "linkup.so",
    "https://parallel.ai/pricing": "parallel.ai",
    "https://www.searchapi.io/pricing": "searchapi.io",
    "https://serpapi.com/pricing": "serpapi.com",
    "https://www.weatherapi.com/pricing.aspx": "weatherapi.com",
    "https://stormglass.io/pricing/": "stormglass.io",
    "https://www.worldweatheronline.com/weather-api/pricing/": "worldweatheronline.com",
    "https://open-meteo.com/en/pricing": "open-meteo.com",
    "https://www.weatherbit.io/pricing": "weatherbit.io",
    "https://www.geoapify.com/pricing/": "geoapify.com",
    "https://geocode.earth/": "geocode.earth",
    "https://sendlayer.com/pricing/": "sendlayer.com",
    "https://websearchapi.ai/pricing": "websearchapi.ai",
    "https://www.xweather.com/pricing/weather-api-subscription": "xweather.com",
    "https://geocodify.com/pricing": "geocodify.com",
}


@pytest.mark.parametrize("url,domain", PAPER.items())
def test_apis_of_the_paper(url, domain):
    assert official_domain(url) == domain


@pytest.mark.parametrize("url,domain", [
    ("https://api.example.co.uk/pricing", "example.co.uk"),
    ("https://myapi.github.io/docs", "myapi.github.io"),
    ("HTTPS://WWW.Example.COM:8443/pricing", "example.com"),
])
def test_shared_suffixes_case_and_port(url, domain):
    assert official_domain(url) == domain


@pytest.mark.parametrize("url", ["http://localhost:8000/pricing", "http://127.0.0.1/", "http://[::1]/", "https://github.io/",
                                 "https://co.uk/", "http://intranet/pricing", "http://printer.local/", "https:///pricing"])
def test_no_public_domain(url):
    assert official_domain(url) is None
