"""Let a caller account for provider retries without exposing its state."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar


_retry_scope: ContextVar[tuple[Callable[[], None], bool] | None] = ContextVar("model_retry_hook", default=None)


@contextmanager
def count_model_retries(charge_retry: Callable[[], None]) -> Iterator[None]:
    token = _retry_scope.set((charge_retry, False))
    try:
        yield
    finally:
        _retry_scope.reset(token)


def record_model_attempt() -> None:
    if scope := _retry_scope.get():
        charge_retry, first_attempt_seen = scope
        if first_attempt_seen:
            charge_retry()
        else:
            _retry_scope.set((charge_retry, True))
