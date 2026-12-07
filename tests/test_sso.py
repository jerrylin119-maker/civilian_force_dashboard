import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sso  # noqa: E402


class SsoTokenTests(unittest.TestCase):
    def _user(self, **kwargs):
        base = {"acct": "demo-unit", "unit": "臺東分隊", "role": "unit", "battalion": "臺東大隊"}
        base.update(kwargs)
        return base

    def test_vector_matches_documented_json_and_hmac(self):
        import hashlib
        import hmac
        payload = sso.b64url_encode(sso.TEST_VECTOR_JSON.encode("utf-8"))
        signature = sso.b64url_encode(
            hmac.new(sso.TEST_VECTOR_SECRET.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest()
        )
        self.assertEqual(payload + "." + signature, sso.TEST_VECTOR_TOKEN)
        self.assertNotIn("=", sso.TEST_VECTOR_TOKEN)
        self.assertNotIn("+", sso.TEST_VECTOR_TOKEN)
        self.assertNotIn("/", payload)
        decoded = sso.b64url_decode(payload).decode("utf-8")
        self.assertEqual(decoded, sso.TEST_VECTOR_JSON)
        self.assertIn("臺東分隊", decoded)
        self.assertNotIn("\\u", decoded)

    def test_sign_reproduces_vector_and_verify_accepts_it(self):
        claims = sso.TEST_VECTOR["claims"]
        token = sso.sign_token(
            sso.TEST_VECTOR_SECRET, claims, now=sso.TEST_VECTOR["now"], nonce=claims["nonce"],
        )
        self.assertEqual(token, sso.TEST_VECTOR_TOKEN)
        got = sso.verify_token(sso.TEST_VECTOR_SECRET, token, now=sso.TEST_VECTOR["now"])
        self.assertEqual(got, claims)

    def test_expired_and_future_tokens_are_rejected(self):
        token = sso.sign_token("secret", self._user(), now=1_000, nonce="n")
        sso.verify_token("secret", token, now=1_000 + sso.TOKEN_TTL)
        sso.verify_token("secret", token, now=1_000 + sso.TOKEN_TTL + sso.CLOCK_SKEW)
        with self.assertRaises(sso.TokenError):
            sso.verify_token("secret", token, now=1_000 + sso.TOKEN_TTL + sso.CLOCK_SKEW + 1)
        with self.assertRaises(sso.TokenError):
            sso.verify_token("secret", token, now=1_000 - sso.CLOCK_SKEW - 1)

    def test_tampered_payload_or_signature_is_rejected(self):
        token = sso.sign_token("secret", self._user(), now=1_000, nonce="n")
        payload, sig = token.split(".")
        with self.assertRaises(sso.TokenError):
            sso.verify_token("secret", payload[:-1] + ("A" if payload[-1] != "A" else "B") + "." + sig, now=1_000)
        with self.assertRaises(sso.TokenError):
            sso.verify_token("secret", payload + "." + ("A" if sig[-1] != "A" else "B") + sig[1:], now=1_000)
        with self.assertRaises(sso.TokenError):
            sso.verify_token("other-secret", token, now=1_000)

    def test_role_issuer_and_empty_secret(self):
        with self.assertRaises(sso.TokenError):
            sso.sign_token("secret", self._user(role="分隊"), now=1_000, nonce="n")
        token = sso.sign_token("secret", self._user(role="admin", unit="", battalion=""), now=1_000, nonce="n")
        claims = sso.verify_token("secret", token, now=1_100)
        self.assertEqual(claims["iss"], "portal")
        self.assertEqual(claims["role"], "admin")
        with self.assertRaises(sso.TokenError):
            sso.sign_token("   ", self._user(), now=1_000, nonce="n")

    def test_padding_is_rejected_so_apps_script_must_strip_equals(self):
        token = sso.sign_token("secret", self._user(), now=1_000, nonce="n")
        payload, sig = token.split(".")
        with self.assertRaises(sso.TokenError):
            sso.verify_token("secret", payload + "=." + sig, now=1_000)

    def test_append_sso_query_and_fragment(self):
        url = sso.append_sso("https://volunteerassessment.streamlit.app/path?tab=1#top", "aaa.bbb")
        self.assertEqual(url, "https://volunteerassessment.streamlit.app/path?tab=1&sso=aaa.bbb#top")
        replaced = sso.append_sso(url, "ccc.ddd")
        self.assertIn("sso=ccc.ddd", replaced)
        self.assertNotIn("aaa.bbb", replaced)
        self.assertEqual(sso.append_sso("https://ttfd-volunteer.streamlit.app/", "aaa.bbb"),
                         "https://ttfd-volunteer.streamlit.app/?sso=aaa.bbb")

    def test_fresh_tokens_differ_and_live_180_seconds(self):
        a = sso.sign_token("secret", self._user(), now=5_000)
        b = sso.sign_token("secret", self._user(), now=5_000)
        self.assertNotEqual(a, b)
        claims = sso.verify_token("secret", a, now=5_000)
        self.assertEqual(claims["exp"], 5_000 + 180)


if __name__ == "__main__":
    unittest.main()
