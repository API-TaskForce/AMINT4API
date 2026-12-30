"""Errors of extract_datasheet(). Any other exception is a fault of the installation or of the code."""
from __future__ import annotations


class ExtractionError(Exception):
    """An extraction that ended without a Datasheet. `cost_usd` is what was spent."""

    def __init__(self, message: str, cost_usd: float = 0.0):
        super().__init__(message)
        self.cost_usd = cost_usd


class InvalidInput(ExtractionError):
    """The name, the URL, the domains or the working folder are not valid."""


class InvalidCredential(ExtractionError):
    """The key of the model provider is missing or refused."""


class ProviderError(ExtractionError):
    """The model provider failed and there is no result to return."""


class LimitReached(ExtractionError):
    """The spending limit was reached. The requests in progress finished, so the cost can pass it."""


class Cancelled(ExtractionError):
    """The caller cancelled the extraction."""


class NoSourcesFound(ExtractionError):
    """No page with information about the plans or limits of the API could be read."""

    def __init__(self, message: str, failed_pages: list[dict] | None = None, cost_usd: float = 0.0):
        super().__init__(message, cost_usd)
        self.failed_pages = failed_pages or []
