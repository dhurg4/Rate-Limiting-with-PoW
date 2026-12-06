from collections import defaultdict, deque
import time
from typing import Dict


class SlidingWindowLog:
    """Sliding Window Log rate limiter tracking per-client request timestamps."""

    def __init__(self, window_size: float = 60.0, max_requests: int = 5):
        self.window_size = window_size
        self.max_requests = max_requests
        self.request_logs: Dict[str, deque] = defaultdict(deque)

    def record_and_count(self, client_id: str) -> int:
        """
        Prune expired timestamps, record the current request, and return
        the total number of requests made by client_id within window_size.
        """
        now = time.time()
        client_log = self.request_logs[client_id]

        while client_log and (now - client_log[0]) > self.window_size:
            client_log.popleft()

        client_log.append(now)
        return len(client_log)

    def get_count(self, client_id: str) -> int:
        """
        Prune expired timestamps and return the current request count
        without recording a new request.
        """
        now = time.time()
        client_log = self.request_logs[client_id]

        while client_log and (now - client_log[0]) > self.window_size:
            client_log.popleft()

        return len(client_log)
