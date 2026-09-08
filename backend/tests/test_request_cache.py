"""
Unit tests for app/core/cache.py — the in-process TTL caches that removed
the two Supabase round trips every authenticated request used to pay.

Pure logic, no database and no network: run with
`python -m unittest tests.test_request_cache -v` or under pytest.
"""
import base64
import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core import cache  # noqa: E402


def _jwt_with_exp(exp_epoch_seconds: float) -> str:
    """A structurally valid JWT whose payload carries `exp`. The signature is
    deliberately junk — cache.py only reads `exp` to bound a cache lifetime
    and never trusts the token itself for authentication."""
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp_epoch_seconds}).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


class TTLCacheTests(unittest.TestCase):
    def test_miss_and_hit_are_distinguishable(self):
        c = cache.TTLCache()
        hit, value = c.get("absent")
        self.assertFalse(hit)
        self.assertIsNone(value)

        c.set("present", "x", ttl_seconds=60)
        hit, value = c.get("present")
        self.assertTrue(hit)
        self.assertEqual(value, "x")

    def test_cached_none_is_a_hit_not_a_miss(self):
        # This distinction is what lets the auth dependency cache "this user
        # genuinely has no profiles row yet" without re-querying every time.
        c = cache.TTLCache()
        c.set("k", None, ttl_seconds=60)
        hit, value = c.get("k")
        self.assertTrue(hit)
        self.assertIsNone(value)

    def test_entry_expires(self):
        c = cache.TTLCache()
        c.set("k", "v", ttl_seconds=0.05)
        self.assertTrue(c.get("k")[0])
        time.sleep(0.08)
        self.assertFalse(c.get("k")[0])

    def test_non_positive_ttl_stores_nothing(self):
        c = cache.TTLCache()
        c.set("k", "v", ttl_seconds=0)
        self.assertFalse(c.get("k")[0])
        c.set("k", "v", ttl_seconds=-5)
        self.assertFalse(c.get("k")[0])

    def test_invalidate_and_clear(self):
        c = cache.TTLCache()
        c.set("a", 1, ttl_seconds=60)
        c.set("b", 2, ttl_seconds=60)
        c.invalidate("a")
        self.assertFalse(c.get("a")[0])
        self.assertTrue(c.get("b")[0])
        c.clear()
        self.assertFalse(c.get("b")[0])


class TokenTtlTests(unittest.TestCase):
    def test_ttl_follows_the_tokens_own_expiry(self):
        # A token expiring in ~2 minutes must not be cached for the full cap.
        ttl = cache._token_ttl_seconds(_jwt_with_exp(time.time() + 120))
        self.assertGreater(ttl, 60)
        self.assertLess(ttl, 120)

    def test_ttl_is_capped_for_long_lived_tokens(self):
        ttl = cache._token_ttl_seconds(_jwt_with_exp(time.time() + 86_400))
        self.assertEqual(ttl, cache._MAX_TOKEN_TTL_SECONDS)

    def test_already_expired_token_is_never_cached(self):
        self.assertEqual(cache._token_ttl_seconds(_jwt_with_exp(time.time() - 10)), 0.0)

    def test_unparseable_token_falls_back_to_the_default_ttl(self):
        for junk in ["not-a-jwt", "", "a.b", "a.!!!!.c", "a." + base64.urlsafe_b64encode(b"{}").decode() + ".c"]:
            self.assertEqual(
                cache._token_ttl_seconds(junk),
                cache._DEFAULT_TOKEN_TTL_SECONDS,
                msg=f"token {junk!r}",
            )


class ModuleLevelCacheTests(unittest.TestCase):
    def setUp(self):
        cache.clear_all()
        self.addCleanup(cache.clear_all)

    def test_token_identity_round_trip(self):
        token = _jwt_with_exp(time.time() + 300)
        self.assertFalse(cache.get_cached_token_identity(token)[0])

        cache.cache_token_identity(token, "user-1", "farmer@example.com")
        hit, identity = cache.get_cached_token_identity(token)
        self.assertTrue(hit)
        self.assertEqual(identity, ("user-1", "farmer@example.com"))

    def test_expired_token_is_not_served_from_cache(self):
        token = _jwt_with_exp(time.time() - 1)
        cache.cache_token_identity(token, "user-1", None)
        self.assertFalse(cache.get_cached_token_identity(token)[0])

    def test_different_tokens_do_not_collide(self):
        a = _jwt_with_exp(time.time() + 300)
        b = _jwt_with_exp(time.time() + 301)
        cache.cache_token_identity(a, "user-a", None)
        cache.cache_token_identity(b, "user-b", None)
        self.assertEqual(cache.get_cached_token_identity(a)[1][0], "user-a")
        self.assertEqual(cache.get_cached_token_identity(b)[1][0], "user-b")

    def test_profile_invalidation_forces_a_refetch(self):
        cache.cache_profile("user-1", {"role": "FARMER"})
        self.assertTrue(cache.get_cached_profile("user-1")[0])

        cache.invalidate_profile("user-1")
        self.assertFalse(cache.get_cached_profile("user-1")[0])

    def test_invalidating_one_user_leaves_others_cached(self):
        cache.cache_profile("user-1", {"role": "FARMER"})
        cache.cache_profile("user-2", {"role": "VETERINARIAN"})
        cache.invalidate_profile("user-1")
        self.assertFalse(cache.get_cached_profile("user-1")[0])
        self.assertTrue(cache.get_cached_profile("user-2")[0])

    def test_absent_profile_is_cacheable_as_a_real_answer(self):
        cache.cache_profile("user-new", None)
        hit, profile = cache.get_cached_profile("user-new")
        self.assertTrue(hit)
        self.assertIsNone(profile)


if __name__ == "__main__":
    unittest.main()
