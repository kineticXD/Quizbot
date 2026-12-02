"""Tests for v2 bug fixes, security hardening, and upgrades.

Uses stdlib unittest + unittest.mock so it runs both under ``pytest`` and
``python3 -m unittest`` without requiring live MongoDB or Telegram tokens.
"""
from __future__ import annotations

import hashlib
import hmac
import importlib
import sys
import types
import unittest
from unittest.mock import patch


def _ensure_stub(name: str, attrs: dict | None = None) -> types.ModuleType:
    if name in sys.modules:
        return sys.modules[name]
    mod = types.ModuleType(name)
    for k, v in (attrs or {}).items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


# Stub optional external deps if not installed in minimal test environments
if "dotenv" not in sys.modules:
    _ensure_stub("dotenv", {"load_dotenv": lambda *a, **kw: False})


class TestCryptoKeys(unittest.TestCase):
    def test_encrypt_decrypt_roundtrip_and_legacy_plaintext(self) -> None:
        from quizbot.shared import config
        from quizbot.shared.crypto_keys import decrypt_secret, encrypt_secret

        with patch.object(config, "ENCRYPTION_KEY", "test-master-secret-32-bytes"):
            token = encrypt_secret("sk-live-secret-123")
            self.assertTrue(token.startswith("enc:v1:"))
            self.assertNotIn("sk-live-secret-123", token)
            self.assertEqual(decrypt_secret(token), "sk-live-secret-123")
            # Idempotent re-encrypt
            self.assertEqual(encrypt_secret(token), token)
            # Backward-compatible plaintext read
            self.assertEqual(decrypt_secret("legacy-plain-key"), "legacy-plain-key")


class TestPaymentsUtil(unittest.TestCase):
    def test_calc_price_and_webhook_hmac(self) -> None:
        from quizbot.creator_bot.payments_util import (
            calc_price,
            verify_razorpay_payment_signature,
            verify_razorpay_webhook_signature,
        )

        info = calc_price("1_month", 1)
        self.assertEqual(info["price"], 9900)
        self.assertEqual(info["price_inr"], 99.0)

        payload = b'{"event":"payment_link.paid"}'
        secret = "rzp_test_secret"
        sig = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        self.assertTrue(verify_razorpay_webhook_signature(payload, sig, secret=secret))
        self.assertFalse(verify_razorpay_webhook_signature(payload, "bad", secret=secret))

        msg = "plink_1|ref_1|paid|pay_1"
        psig = hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()
        self.assertTrue(
            verify_razorpay_payment_signature("plink_1", "ref_1", "paid", "pay_1", psig, secret=secret)
        )


class TestJsonLogging(unittest.TestCase):
    def test_json_formatter_emits_valid_json(self) -> None:
        import json
        import logging
        from quizbot.shared.json_logging import JsonFormatter, correlation_id_var

        fmt = JsonFormatter()
        token = correlation_id_var.set("req-42")
        try:
            rec = logging.LogRecord("test", logging.INFO, __file__, 1, "hello %s", ("world",), None)
            parsed = json.loads(fmt.format(rec))
            self.assertEqual(parsed["msg"], "hello world")
            self.assertEqual(parsed["correlation_id"], "req-42")
            self.assertEqual(parsed["level"], "INFO")
        finally:
            correlation_id_var.reset(token)


class TestQuizExport(unittest.TestCase):
    def test_markdown_and_anki_export(self) -> None:
        from quizbot.shared.quiz_file_import import export_quiz_anki_tsv, export_quiz_markdown

        qs = [
            {
                "question": "Capital of India?",
                "options": ["Mumbai", "New Delhi"],
                "correct_option_id": 1,
                "explanation": "New Delhi is the capital.",
            }
        ]
        md = export_quiz_markdown("Geo Quiz", qs)
        self.assertIn("# Geo Quiz", md)
        self.assertIn("✅ B) New Delhi", md)

        tsv = export_quiz_anki_tsv(qs)
        self.assertIn("Capital of India?\tNew Delhi", tsv)


class TestAIParserHardening(unittest.TestCase):
    def test_trailing_comma_truncated_array_and_string_indices(self) -> None:
        # Stub aiohttp/pymongo only if missing so ai_providers imports cleanly
        if "aiohttp" not in sys.modules:
            _ensure_stub("aiohttp", {"ClientSession": object, "ClientTimeout": object, "ClientError": Exception})
        if "pymongo" not in sys.modules:
            _ensure_stub("pymongo", {"AsyncMongoClient": object})
            _ensure_stub("pymongo.asynchronous", {})
            _ensure_stub("pymongo.asynchronous.collection", {"AsyncCollection": object})
            _ensure_stub("pymongo.asynchronous.database", {"AsyncDatabase": object})

        from quizbot.runner_bot.ai_providers import build_explanation_prompt, parse_ai_questions

        raw = '''```json
        [
          {"q": "2+2?", "o": ["3", "4", "5"], "c": ["1"], "e": "Basic math"},
          {"q": "2+2?", "o": ["3", "4", "5"], "c": ["1"], "e": "Duplicate should drop"},
          {"q": "Truncated item", "o": ["A", "B"
        ```'''
        parsed = parse_ai_questions(raw)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["question"], "2+2?")
        self.assertEqual(parsed[0]["correct_option_id"], 1)

        prompt = build_explanation_prompt(parsed)
        self.assertIn("2+2?", prompt)


if __name__ == "__main__":
    unittest.main()
