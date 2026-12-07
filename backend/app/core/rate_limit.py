import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

# Скользящее окно в памяти процесса: достаточно для монолита с одним экземпляром.
# При горизонтальном масштабировании лимитер переносится в Redis.
_windows: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def reset_rate_limits() -> None:
    _windows.clear()


def check_rate_limit(scope: str, key: str, limit: int, window_seconds: float) -> None:
    now = time.monotonic()
    bucket = _windows[(scope, key)]
    while bucket and bucket[0] <= now - window_seconds:
        bucket.popleft()

    if len(bucket) >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "rate_limited",
                "message": "Слишком много попыток. Повторите запрос позже.",
            },
        )
    bucket.append(now)


def rate_limit(scope: str, limit: int, window_seconds: float) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        check_rate_limit(scope, client, limit, window_seconds)

    return dependency
