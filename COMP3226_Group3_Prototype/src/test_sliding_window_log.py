import unittest

from sliding_window_log import LimiterCapacityExceeded, SlidingWindowLog


class SlidingWindowLogTests(unittest.TestCase):
    def setUp(self):
        self.log = SlidingWindowLog(window_size=60.0, max_requests=5)

    def test_counts_within_window(self):
        for i in range(1, 6):
            self.assertEqual(self.log.record_and_count("a", now=100.0 + i), i)

    def test_requests_expire_after_window(self):
        self.log.record_and_count("a", now=100.0)
        self.log.record_and_count("a", now=110.0)
        # 100.0 is now 61 s old and drops out; 110.0 stays.
        self.assertEqual(self.log.record_and_count("a", now=161.0), 2)

    def test_clients_are_independent(self):
        self.log.record_and_count("a", now=100.0)
        self.log.record_and_count("a", now=101.0)
        self.assertEqual(self.log.record_and_count("b", now=102.0), 1)

    def test_get_count_does_not_record_or_create_entries(self):
        self.assertEqual(self.log.get_count("ghost", now=100.0), 0)
        self.assertNotIn("ghost", self.log.request_logs)

        self.log.record_and_count("a", now=100.0)
        self.assertEqual(self.log.get_count("a", now=101.0), 1)
        self.assertEqual(self.log.get_count("a", now=102.0), 1)

    def test_get_count_removes_fully_expired_client(self):
        self.log.record_and_count("a", now=100.0)
        self.assertEqual(self.log.get_count("a", now=200.0), 0)
        self.assertNotIn("a", self.log.request_logs)

    def test_idle_clients_are_swept(self):
        # Many throwaway identities, as an attacker minting client IDs would use.
        for i in range(1000):
            self.log.record_and_count(f"spoof-{i}", now=100.0)
        self.assertEqual(len(self.log.request_logs), 1000)

        # A later request, one window on, triggers the sweep.
        self.log.record_and_count("real", now=200.0)
        self.assertEqual(list(self.log.request_logs), ["real"])

    def test_active_client_cap_rejects_new_client_without_evicting(self):
        log = SlidingWindowLog(max_clients=2)
        log.record_and_count("a", now=100.0)
        log.record_and_count("b", now=100.0)

        with self.assertRaises(LimiterCapacityExceeded):
            log.record_and_count("c", now=101.0)

        self.assertEqual(set(log.request_logs), {"a", "b"})

    def test_expired_client_frees_capacity(self):
        log = SlidingWindowLog(max_clients=1)
        log.record_and_count("old", now=100.0)

        self.assertEqual(log.record_and_count("new", now=161.0), 1)
        self.assertEqual(list(log.request_logs), ["new"])

    def test_per_client_request_cap_rejects_without_recording_extra(self):
        log = SlidingWindowLog(max_requests_per_client=2)
        log.record_and_count("a", now=100.0)
        log.record_and_count("a", now=101.0)

        with self.assertRaises(LimiterCapacityExceeded):
            log.record_and_count("a", now=102.0)

        self.assertEqual(log.get_count("a", now=102.0), 2)

if __name__ == "__main__":
    unittest.main()
