from collections import defaultdict, deque
import time
from typing import Dict, Optional

class LimiterCapacityExceeded(RuntimeError):
    """The limiter cannot safely track another request."""

class SlidingWindowLog:
    """Sliding Window Log rate limiter tracking per-client request timestamps."""

    def __init__(
        self,
        window_size: float = 60.0,
        max_requests: int = 5,
        max_clients: int = 1000,
        max_requests_per_client: int = 1000,
    ):
        if max_clients < 1 or max_requests_per_client < 1:
            raise ValueError("Limiter capacity values must be positive")

        self.window_size = window_size
        self.max_requests = max_requests
        self.max_clients = max_clients
        self.max_requests_per_client = max_requests_per_client
        self.request_logs: Dict[str, deque] = defaultdict(deque)
        self._last_sweep: Optional[float] = None

    def _prune(self, client_log: deque, now: float) -> None:
        while client_log and (now - client_log[0]) > self.window_size:
            client_log.popleft()

    def _sweep(self, now: float, force: bool = False) -> None:
        """Drop clients with no requests left in the window."""
        if not force:
            if self._last_sweep is None:
                self._last_sweep = now
                return
            if now - self._last_sweep < self.window_size:
                return

        self._last_sweep = now
        for client_id in list(self.request_logs):
            log = self.request_logs[client_id]
            self._prune(log, now)
            if not log:
                del self.request_logs[client_id]

    def record_and_count(self, client_id: str, now: Optional[float] = None) -> int:
        """Record a request and return its client's count in the window."""
        now = time.time() if now is None else now
        self._sweep(now)

        client_log = self.request_logs.get(client_id)

        if client_log is None:
            if len(self.request_logs) >= self.max_clients:
                self._sweep(now, force=True)
                if len(self.request_logs) >= self.max_clients:
                    raise LimiterCapacityExceeded(
                        "Maximum tracked clients reached"
                    )

            client_log = deque()
            self.request_logs[client_id] = client_log

        self._prune(client_log, now)

        if len(client_log) >= self.max_requests_per_client:
            raise LimiterCapacityExceeded(
                "Maximum tracked requests per client reached"
            )

        client_log.append(now)
        return len(client_log)

    def get_count(self, client_id: str, now: Optional[float] = None) -> int:
        """
        Prune expired timestamps and return the current request count
        without recording a new request.
        """
        now = time.time() if now is None else now
        client_log = self.request_logs.get(client_id)
        if client_log is None:
            return 0

        self._prune(client_log, now)
        if not client_log:
            del self.request_logs[client_id]
            return 0

        return len(client_log)


