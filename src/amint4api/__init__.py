"""A-MINT4API: extraction of Datasheets (ACM2YAML) for Product APIs."""

__version__ = "2.6.1.dev0"
BASE_VERSION = "2.6.0"      # the version of the paper, with the same prompts and behaviour

from .api import ExtractionResult, extract_datasheet  # noqa: E402  (the version is needed first)
from .errors import (ExtractionError, InvalidCredential, InvalidInput, NoSourcesFound,  # noqa: E402
                     ProviderError)

__all__ = ["ExtractionError", "ExtractionResult", "InvalidCredential", "InvalidInput", "NoSourcesFound",
           "ProviderError", "extract_datasheet"]
