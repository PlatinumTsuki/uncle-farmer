"""Restore saved Sound Silencer rules once per game/configuration, off the UI thread."""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence

from . import settings, silencer
from .link import AgentLink


TELL_AFTER = 3      # failed tries in a row before the player is told: a game still starting fails the first ones


class SoundRestore:
    def __init__(self, tell: Callable[[int], None] | None = None) -> None:
        """tell(pid) is called, from the worker, once for a game whose saved list still can't be
        applied after TELL_AFTER tries (the player would think the sounds are muted and hear them)."""
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.applied: dict[int, str] = {}
        self.retry: dict[int, float] = {}
        self.failures: dict[int, int] = {}
        self.tell = tell

    def sync(self, pids: Sequence[int]) -> None:
        if self.closed.is_set() or not self.lock.acquire(blocking=False):
            return

        def work() -> None:
            try:
                data = settings.load_app()
                if "sound_silencer" not in data:
                    return
                rules = silencer.validate(data["sound_silencer"])
                text = silencer.mute_text(rules)
                for pid in {*self.applied, *self.retry, *self.failures}:
                    if pid not in pids:     # a game that never took the list has no entry in applied
                        self.applied.pop(pid, None)
                        self.retry.pop(pid, None)
                        self.failures.pop(pid, None)
                for pid in pids:
                    if self.closed.is_set():
                        break
                    if self.applied.get(pid) == text or self.retry.get(pid, 0) > time.monotonic():
                        continue
                    try:
                        with AgentLink(pid=pid, timeout=2) as link:
                            silencer.apply_saved(link)
                        self.applied[pid] = text
                        self.retry.pop(pid, None)
                        self.failures.pop(pid, None)
                    except (ValueError, RuntimeError, OSError) as error:
                        if pid not in self.retry:
                            logging.getLogger(__name__).warning("Sound Silencer restore: %s", error)
                        self.retry[pid] = time.monotonic() + 5
                        self.failures[pid] = self.failures.get(pid, 0) + 1
                        if self.failures[pid] == TELL_AFTER and self.tell is not None:
                            self.tell(pid)
            except (ValueError, RuntimeError, OSError) as error:
                logging.getLogger(__name__).warning("Invalid Sound Silencer settings: %s", error)
            finally:
                self.lock.release()

        threading.Thread(target=work, name="sound-silencer-restore", daemon=True).start()

    def close(self) -> None:
        self.closed.set()
