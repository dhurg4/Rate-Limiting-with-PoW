import hashlib
import time
import unittest
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import pow_challenge as pc


class ReplayCacheTests(unittest.TestCase):
    def setUp(self):
        self.original_cache = pc._used
        self.original_limit = pc.MAX_USED_CHALLENGES
        pc._used = OrderedDict()
        pc.MAX_USED_CHALLENGES = 50_000

    def tearDown(self):
        pc._used = self.original_cache
        pc.MAX_USED_CHALLENGES = self.original_limit

    def make_challenge(self):
        challenge = pc.generate_challenge("test-client", difficulty=1)
        return challenge, pc.solve(challenge)

    def invalid_nonce(self, challenge):
        for nonce in range(100):
            digest = hashlib.sha256(
                f'{challenge["salt"]}{nonce}'.encode()
            ).digest()
            if pc.leading_zero_bits(digest) < challenge["difficulty"]:
                return nonce
        self.fail("Could not find an invalid nonce")

    def test_valid_proof_is_accepted_once(self):
        challenge, nonce = self.make_challenge()

        self.assertEqual(
            pc.verify_solution(challenge, nonce, "test-client"),
            (True, pc.OK),
        )
        self.assertEqual(
            pc.verify_solution(challenge, nonce, "test-client"),
            (False, pc.REPLAYED),
        )

    def test_expiry_boundary(self):
        before, before_nonce = self.make_challenge()
        self.assertEqual(
            pc.verify_solution(
                before, before_nonce, "test-client",
                now=before["expires"] - 0.001,
            ),
            (True, pc.OK),
        )
        at, at_nonce = self.make_challenge()
        self.assertEqual(
            pc.verify_solution(
                at, at_nonce, "test-client",
                now=at["expires"],
            ),
            (False, pc.EXPIRED),
        )
        after, after_nonce = self.make_challenge()
        self.assertEqual(
            pc.verify_solution(
                after, after_nonce, "test-client",
                now=after["expires"] + 0.001,
            ),
            (False, pc.EXPIRED),
        )

    def test_tampered_challenge_is_rejected(self):
        challenge, nonce = self.make_challenge()
        challenge["difficulty"] = 2

        self.assertEqual(
            pc.verify_solution(challenge, nonce, "test-client"),
            (False, pc.BAD_SIGNATURE),
        )

    def test_wrong_client_is_rejected(self):
        challenge, nonce = self.make_challenge()

        self.assertEqual(
            pc.verify_solution(challenge, nonce, "different-client"),
            (False, pc.WRONG_CLIENT),
        )

    def test_invalid_nonce_is_rejected(self):
        challenge, _ = self.make_challenge()
        nonce = self.invalid_nonce(challenge)

        self.assertEqual(
            pc.verify_solution(challenge, nonce, "test-client"),
            (False, pc.BAD_POW),
        )

    def test_full_cache_preserves_live_id(self):
        live_id = "existing-live-challenge"
        pc._used[live_id] = int(time.time()) + 60
        pc.MAX_USED_CHALLENGES = 1

        challenge, nonce = self.make_challenge()
        result = pc.verify_solution(challenge, nonce, "test-client")

        self.assertEqual(result, (False, pc.CACHE_FULL))
        self.assertIn(live_id, pc._used)
        self.assertNotIn(challenge["id"], pc._used)

    def test_concurrent_replay_only_succeeds_once(self):
        challenge, nonce = self.make_challenge()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(
                lambda _: pc.verify_solution(
                    challenge, nonce, "test-client"
                ),
                range(2),
            ))

        self.assertEqual(results.count((True, pc.OK)), 1)
        self.assertEqual(results.count((False, pc.REPLAYED)), 1)


if __name__ == "__main__":
    unittest.main()
