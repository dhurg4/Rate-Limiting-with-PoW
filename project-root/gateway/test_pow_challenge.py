import time
import unittest
from collections import OrderedDict

import pow_challenge as pc


class ReplayCacheTests(unittest.TestCase):
    def setUp(self):
        self.original_cache = pc._used
        self.original_limit = pc.MAX_USED_CHALLENGES
        pc._used = OrderedDict()
        pc.MAX_USED_CHALLENGES = 1

    def tearDown(self):
        pc._used = self.original_cache
        pc.MAX_USED_CHALLENGES = self.original_limit

    def test_valid_proof_cannot_be_replayed(self):
        challenge = pc.generate_challenge("test-client", difficulty=1)
        nonce = pc.solve(challenge)

        self.assertEqual(
            pc.verify_solution(challenge, nonce, "test-client"),
            (True, pc.OK),
        )
        self.assertEqual(
            pc.verify_solution(challenge, nonce, "test-client"),
            (False, pc.REPLAYED),
        )

    def test_full_cache_preserves_live_id_and_rejects_new_proof(self):
        live_id = "existing-live-challenge"
        pc._used[live_id] = int(time.time()) + 60

        challenge = pc.generate_challenge("test-client", difficulty=1)
        nonce = pc.solve(challenge)

        self.assertEqual(
            pc.verify_solution(challenge, nonce, "test-client"),
            (False, pc.CACHE_FULL),
        )
        self.assertIn(live_id, pc._used)
        self.assertNotIn(challenge["id"], pc._used)


if __name__ == "__main__":
    unittest.main()
