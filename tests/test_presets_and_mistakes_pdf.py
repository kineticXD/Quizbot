import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent.parent / rel_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class TestPresetsAndMistakesPDF(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved_modules = dict(sys.modules)

        # Lightweight stubs only for importing setup_wizard & pdf_reports in isolation
        tg = types.ModuleType("telegram")
        tg.Update = type("Update", (), {})
        tg.InlineKeyboardButton = lambda text, callback_data=None, **kw: SimpleNamespace(text=text, callback_data=callback_data)
        tg.InlineKeyboardMarkup = lambda rows: SimpleNamespace(inline_keyboard=rows)
        tg_const = types.ModuleType("telegram.constants")
        tg_const.ParseMode = SimpleNamespace(HTML="HTML", MARKDOWN="MARKDOWN")
        tg_ext = types.ModuleType("telegram.ext")
        tg_ext.Application = type("Application", (), {})
        tg_ext.CallbackQueryHandler = lambda *a, **kw: None
        tg_ext.ContextTypes = SimpleNamespace(DEFAULT_TYPE=object)

        sys.modules["telegram"] = tg
        sys.modules["telegram.constants"] = tg_const
        tg_err = types.ModuleType("telegram.error")
        for _ename in ("BadRequest", "NetworkError", "RetryAfter", "TelegramError", "TimedOut"):
            setattr(tg_err, _ename, Exception)
        sys.modules["telegram.error"] = tg_err
        sys.modules["telegram.ext"] = tg_ext

        # Pre-register stub package for quizbot.runner_bot.handlers so __init__.py isn't executed
        if "quizbot.runner_bot.handlers" not in sys.modules:
            pkg = types.ModuleType("quizbot.runner_bot.handlers")
            pkg.__path__ = [str(Path(__file__).resolve().parent.parent / "quizbot/runner_bot/handlers")]
            sys.modules["quizbot.runner_bot.handlers"] = pkg

        if "quizbot.database" not in sys.modules:
            db_mod = types.ModuleType("quizbot.database")
            db_mod.QuizPrefsRepository = object
            db_mod.get_db = lambda: None
            sys.modules["quizbot.database"] = db_mod

        if "quizbot.runner_bot.quiz_utils" not in sys.modules:
            qu = types.ModuleType("quizbot.runner_bot.quiz_utils")
            qu.check_batch_access = AsyncMock()
            qu.resolve_quiz_access = AsyncMock()
            qu.is_correct = lambda chosen, correct: list(chosen or []) == list(correct or [])
            sys.modules["quizbot.runner_bot.quiz_utils"] = qu

        cls.setup_wizard = _load_module(
            "quizbot.runner_bot.handlers.setup_wizard",
            "quizbot/runner_bot/handlers/setup_wizard.py",
        )
        cls.pdf_reports = _load_module(
            "quizbot.runner_bot.pdf_reports",
            "quizbot/runner_bot/pdf_reports.py",
        )
        cls.state = sys.modules["quizbot.runner_bot.state"]

    @classmethod
    def tearDownClass(cls):
        for k in list(sys.modules.keys()):
            if k not in cls._saved_modules:
                sys.modules.pop(k, None)
        sys.modules.update(cls._saved_modules)

    def test_presets_have_mistakes_pdf_enabled(self):
        self.assertTrue(self.setup_wizard._QUIZ_PREFS_DEFAULTS["mistakes_pdf"])
        for key in ("upsc", "ssc", "rapid", "practice"):
            self.assertIn(key, self.setup_wizard.QUIZ_PRESETS)
            self.assertTrue(self.setup_wizard.QUIZ_PRESETS[key]["mistakes_pdf"])
            self.assertGreater(self.setup_wizard.QUIZ_PRESETS[key]["timer_override"], 0)

    async def test_show_correct_mark_prompt_includes_presets(self):
        chat_id = -100999111
        self.state.pending_quiz_settings[chat_id] = {
            "quiz": {"quiz_name": "Polity & Economy <Test>"},
            "initiator_id": 7889403389,
        }
        try:
            sent_mock = AsyncMock(return_value=SimpleNamespace(message_id=42))
            with (
                patch.object(
                    self.setup_wizard,
                    "_get_quiz_prefs",
                    new=AsyncMock(return_value={**self.setup_wizard._QUIZ_PREFS_DEFAULTS, "is_default": True}),
                ),
                patch.object(self.setup_wizard, "safe_send_message", new=sent_mock),
            ):
                await self.setup_wizard.show_correct_mark_prompt(SimpleNamespace(), chat_id)
            sent_mock.assert_awaited_once()
            kwargs = sent_mock.call_args.kwargs
            kb = kwargs["reply_markup"]
            callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]
            self.assertIn(f"qs_qs_{chat_id}_go", callbacks)
            self.assertIn(f"qs_preset_{chat_id}_upsc", callbacks)
            self.assertIn(f"qs_preset_{chat_id}_ssc", callbacks)
            self.assertIn(f"qs_preset_{chat_id}_rapid", callbacks)
            self.assertIn(f"qs_preset_{chat_id}_practice", callbacks)
            self.assertIn(f"qs_custom_{chat_id}_go", callbacks)
        finally:
            self.state.pending_quiz_settings.pop(chat_id, None)

    def test_collect_participant_mistakes(self):
        questions = [
            {
                "question": "Capital of India?",
                "options": ["Mumbai", "New Delhi", "Kolkata", "Chennai"],
                "correct_option_id": 1,
                "explanation": "New Delhi is the capital.",
            },
            {
                "question": "2 + 2 = ?",
                "options": ["3", "4", "5", "6"],
                "correct_option_id": 1,
                "explanation": "",
            },
        ]
        polls = {
            "p1": {"question_index": 0, "correct_option": [1]},
            "p2": {"question_index": 1, "correct_option": [1]},
        }
        user_summary = [
            {
                "user_id": 101,
                "name": "Mukesh",
                "score": 0.75,
                "correct": 1,
                "wrong": 1,
                "answers": {
                    "p1": {"option": [0]},
                    "p2": {"option": [1]},
                },
            },
            {
                "user_id": 102,
                "name": "Perfect User",
                "score": 2.0,
                "correct": 2,
                "wrong": 0,
                "answers": {
                    "p1": {"option": [1]},
                    "p2": {"option": [1]},
                },
            },
        ]
        rows = self.pdf_reports.collect_participant_mistakes(questions, user_summary, polls)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(rows[0]["mistakes"]), 1)
        m = rows[0]["mistakes"][0]
        self.assertEqual(m["q_num"], 1)
        self.assertEqual(m["chosen"], "A) Mumbai")
        self.assertEqual(m["correct"], "B) New Delhi")
        self.assertEqual(m["explanation"], "New Delhi is the capital.")
        self.assertEqual(len(rows[1]["mistakes"]), 0)


if __name__ == "__main__":
    unittest.main()
