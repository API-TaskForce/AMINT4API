"""What one extraction needs besides its settings: the key of the model provider.

It travels in `settings.llm.control`, which is not part of the recorded settings.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Control:
    api_key: str = field(repr=False)
