"""What one extraction needs besides its settings: the key of the model provider, its spending limit,
its cancellation and who follows its progress.

It travels in `settings.llm.control`, which is not part of the recorded settings.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


class Stop(BaseException):
    """End the extraction now. It is not an Exception because the stages catch every Exception of a call
    and go on with the next page. extract_datasheet() turns it into LimitReached or Cancelled."""


class LimitStop(Stop):
    pass


class CancelStop(Stop):
    pass


@dataclass(frozen=True)
class Progress:
    stage: str              # discovery, snapshot, routing, extraction, merge or generation
    state: str              # started or finished
    cost_usd: float         # spent so far


@dataclass
class Control:
    api_key: str = field(repr=False)
    max_cost_usd: float | None = None
    on_progress: Callable[[Progress], None] | None = None
    cancel: threading.Event | None = None
    spent: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def check(self) -> None:
        """Before each request to the model and each stage. Requests already in progress finish, so the
        final cost can pass the limit."""
        if self.cancel is not None and self.cancel.is_set():
            raise CancelStop
        if self.max_cost_usd is not None and self.spent >= self.max_cost_usd:
            raise LimitStop

    def spend(self, cost_usd: float) -> None:
        with self._lock:
            self.spent += cost_usd

    def report(self, stage: str, state: str) -> None:
        if self.on_progress is not None:
            try:
                self.on_progress(Progress(stage, state, round(self.spent, 6)))
            except Exception:
                log.exception("on_progress failed; the extraction goes on")
        if state == "started":
            self.check()
