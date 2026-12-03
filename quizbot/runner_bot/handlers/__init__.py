"""
Advance Quiz Bot — Open Source Project
This project was originally developed by Gagan (github.com/devgaganin).
Reference: https://t.me/advance_quiz_bot
The codebase has been reviewed and verified with the assistance of Claude AI.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import Application, ApplicationHandlerStop, ContextTypes, TypeHandler

from quizbot.shared import config

from . import admin, ai_quiz, creator, creator_admin, creator_batches, creator_reports, mix, pdf_quiz, poll_quiz, poll_settings, quiz_play, reports, scheduling, setup_wizard, translation

_MODULES = (
    quiz_play,     # /start, /skip, /pause, /resume, /stop, /leaderboard, timer controls, poll answers
    setup_wizard,  # qs_* quiz-setup wizard callbacks
    poll_quiz,     # /pollquiz, /pollstop
    poll_settings, # /pollsettings per-user permanent-poll preferences
    mix,           # /mix
    ai_quiz,       # /aiquiz
    pdf_quiz,      # /pdfquiz
    reports,       # /html, /pdf, compare_ callback
    scheduling,    # /schedule, /viewschedule, /cancelschedule
    translation,   # /trans
    creator,       # Bot API-native quiz creation, editing, imports, settings, AI keys and payments
    creator_batches, # Bot API-native batch management
    creator_reports, # Bot API-native HTML and PDF reports
    creator_admin,  # Bot API-native broadcasts and owner utilities
    admin,         # /help, channel command routing (registered last so it doesn't
                   # shadow the more specific per-feature MessageHandlers above)
)


def _is_allowed_participant_dm(update: Update) -> bool:
    """Allow participants in private DM to view their own /mystats, /mistakes,
    and bare /start personal stats card without exposing owner/creator tools."""
    chat = getattr(update, "effective_chat", None)
    if not chat or getattr(chat, "type", None) != "private":
        return False
    cq = getattr(update, "callback_query", None)
    if cq and str(getattr(cq, "data", "") or "").startswith("dmstats:"):
        return True
    msg = getattr(update, "effective_message", None)
    text = (getattr(msg, "text", None) or "").strip()
    if not text.startswith("/"):
        return False
    parts = text.split()
    cmd = parts[0].split("@", 1)[0].lower()
    if cmd in {"/mystats", "/mistakes"}:
        return True
    if cmd == "/start" and len(parts) == 1:
        return True
    return False


async def _owner_only_gate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Drop all updates from non-owners when OWNER_ONLY=true, except poll_answer
    updates (group scoring) and personal DM stats/mistakes commands."""
    if not config.OWNER_ONLY or not config.OWNER_ID:
        return
    if update.poll_answer is not None:
        return
    user = update.effective_user
    if user and user.id != config.OWNER_ID:
        if _is_allowed_participant_dm(update):
            return
        raise ApplicationHandlerStop


def register(application: Application) -> None:
    """Register every handler module's commands/callbacks on `application`."""
    application.add_handler(TypeHandler(Update, _owner_only_gate), group=-100)
    for module in _MODULES:
        module.register(application)
