"""A-MINT4API: extraction of Datasheets (ACM2YAML) for Product APIs."""

__version__ = "2.6.1.dev0"
BASE_VERSION = "2.6.0"      # the version of the paper, with the same prompts and behaviour

from .api import ExtractionResult, extract_datasheet  # noqa: E402  (the version is needed first)
from .control import Progress  # noqa: E402
from .errors import (Cancelled, ExtractionError, InvalidCredential, InvalidInput, LimitReached,  # noqa: E402
                     NoSourcesFound, ProviderError)

__all__ = ["Cancelled", "ExtractionError", "ExtractionResult", "InvalidCredential", "InvalidInput", "LimitReached",
           "NoSourcesFound", "Progress", "ProviderError", "extract_datasheet"]
