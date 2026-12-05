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




class TestLeaderboardFormat(unittest.TestCase):
    def test_brand_no_formula_and_top3_tags(self) -> None:
        from quizbot.shared.leaderboard_format import (
            format_leaderboard_markdown,
            format_leaderboard_plain,
            format_top3_congratulations_html,
        )

        rows = [
            {"user_id": 101, "name": "Alice", "correct": 10, "wrong": 1, "score": 9.75, "total_time": 42},
            {"user_id": 102, "name": "Bob", "correct": 9, "wrong": 2, "score": 8.5, "total_time": 50},
            {"user_id": 103, "name": "Charlie", "correct": 8, "wrong": 3, "score": 7.25, "total_time": 60},
            {"user_id": 104, "name": "Dave", "correct": 5, "wrong": 5, "score": 3.75, "total_time": 70},
        ]
        md = format_leaderboard_markdown("Mega Quiz", rows, total_questions=20)
        self.assertIn("Shikimori Quiz Studio", md)
        self.assertNotIn("Advance Quiz Bot", md)
        self.assertNotIn("Accuracy = correct answers", md)

        plain = format_leaderboard_plain("Mega Quiz", rows, total_questions=20)
        self.assertIn("Shikimori Quiz Studio", plain)
        self.assertNotIn("Advance Quiz Bot", plain)
        self.assertNotIn("Accuracy = correct answers", plain)

        congrats = format_top3_congratulations_html(rows, "Mega Quiz")
        self.assertIn('tg://user?id=101', congrats)
        self.assertIn('tg://user?id=102', congrats)
        self.assertIn('tg://user?id=103', congrats)
        self.assertNotIn('tg://user?id=104', congrats)




class TestOwnerOnlyGate(unittest.TestCase):
    def test_poll_answer_allowed_but_commands_blocked_for_non_owner(self) -> None:
        import asyncio
        import sys
        import types
        from unittest.mock import MagicMock

        class _Stop(Exception):
            pass

        if "telegram" not in sys.modules:
            _ensure_stub("telegram", {"Update": object})
            _ensure_stub("telegram.ext", {
                "Application": object,
                "ApplicationHandlerStop": _Stop,
                "ContextTypes": types.SimpleNamespace(DEFAULT_TYPE=object),
                "TypeHandler": object,
            })

        # Stub handler submodules so quizbot.runner_bot.handlers imports cleanly
        for sub in (
            "admin", "ai_quiz", "creator", "creator_admin", "creator_batches",
            "creator_reports", "mix", "pdf_quiz", "poll_quiz", "poll_settings",
            "quiz_play", "reports", "scheduling", "setup_wizard", "translation",
        ):
            _ensure_stub(f"quizbot.runner_bot.handlers.{sub}", {"register": lambda *a: None})

        from quizbot.runner_bot.handlers import _owner_only_gate
        from quizbot.shared import config

        with patch.object(config, "OWNER_ONLY", True), patch.object(config, "OWNER_ID", 7889403389):
            # Non-owner /skip must be blocked
            cmd_update = MagicMock()
            cmd_update.poll_answer = None
            cmd_update.effective_user = MagicMock(id=999999)
            with self.assertRaises(_Stop):
                asyncio.run(_owner_only_gate(cmd_update, MagicMock()))

            # Non-owner poll_answer must pass through
            vote_update = MagicMock()
            vote_update.poll_answer = MagicMock(user=MagicMock(id=999999))
            vote_update.effective_user = MagicMock(id=999999)
            asyncio.run(_owner_only_gate(vote_update, MagicMock()))

            # Non-owner DM /mystats and bare /start must pass through
            dm_stats = MagicMock()
            dm_stats.poll_answer = None
            dm_stats.callback_query = None
            dm_stats.effective_chat = MagicMock(type="private")
            dm_stats.effective_user = MagicMock(id=999999)
            dm_stats.effective_message = MagicMock(text="/mystats")
            asyncio.run(_owner_only_gate(dm_stats, MagicMock()))

            # Non-owner DM /create must still be blocked
            dm_create = MagicMock()
            dm_create.poll_answer = None
            dm_create.callback_query = None
            dm_create.effective_chat = MagicMock(type="private")
            dm_create.effective_user = MagicMock(id=999999)
            dm_create.effective_message = MagicMock(text="/create")
            with self.assertRaises(_Stop):
                asyncio.run(_owner_only_gate(dm_create, MagicMock()))





class TestAttemptStatsAsyncAggregate(unittest.TestCase):
    def test_get_user_stats_awaits_pymongo_async_aggregate(self) -> None:
        import asyncio
        from unittest.mock import MagicMock
        from quizbot.database.repositories import AttemptRepository

        class _AsyncCursor:
            def __init__(self, docs):
                self._docs = iter(docs)
            def __aiter__(self):
                return self
            async def __anext__(self):
                try:
                    return next(self._docs)
                except StopIteration:
                    raise StopAsyncIteration

        async def _fake_aggregate(pipeline):
            return _AsyncCursor([{
                "total_attempts": 3,
                "completed_attempts": 3,
                "best_score": 18.5,
                "avg_score": 12.0,
                "total_questions": 30,
                "total_correct": 21,
                "total_wrong": 9,
            }])

        mock_col = MagicMock()
        mock_col.aggregate = _fake_aggregate
        mock_db = MagicMock()
        mock_db.collection.return_value = mock_col

        stats = asyncio.run(AttemptRepository(mock_db).get_user_stats(7889403389))
        self.assertEqual(stats["total_correct"], 21)
        self.assertEqual(stats["total_wrong"], 9)
        self.assertEqual(stats["overall_accuracy"], 70.0)




class TestCaseletTxtImport(unittest.TestCase):
    def test_process_txt_preserves_caselet_context(self) -> None:
        from quizbot.shared.quiz_file_import import _process_txt

        sample = """CASELET 1: Test Passage
This is a sufficiently long shared passage for testing caselet extraction across multiple questions in a file upload.

What is the first answer?
A) ✅ One
B) Two

What is the second answer?
A) Alpha
B) ✅ Beta
"""
        out = []
        count = _process_txt(sample, [], out)
        self.assertEqual(count, 2)
        self.assertIn("CASELET 1: Test Passage", out[0]["context"])
        self.assertEqual(out[0]["context"], out[1]["context"])


if __name__ == "__main__":
    unittest.main()
