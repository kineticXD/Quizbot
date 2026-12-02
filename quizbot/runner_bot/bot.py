"""
Advance Quiz Bot — Open Source Project
This project was originally developed by Gagan (github.com/devgaganin).
Reference: https://t.me/advance_quiz_bot
The codebase has been reviewed and verified with the assistance of Claude AI.
"""

from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram import Update
from telegram.ext import Application

from quizbot.shared import config

from . import handlers
from .handlers.admin import watchdog_loop
from .handlers.scheduling import init_schedule_manager
from .state import tasks

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()
_lifecycle_started = False


async def post_init(application: Application) -> None:
    """Runs once after Application.initialize() -- starts the scheduler and
    the background watchdog task idempotently."""
    global _lifecycle_started
    if _lifecycle_started:
        return
    _lifecycle_started = True
    schedule_manager = init_schedule_manager(scheduler, application)
    if not scheduler.running:
        scheduler.start()
    await schedule_manager.restore()
    tasks.spawn(watchdog_loop(), name="watchdog")
    logger.info("Unified Bot API post_init complete (scheduler + watchdog started).")


async def post_shutdown(application: Application) -> None:
    """Tear down resources started by post_init idempotently."""
    global _lifecycle_started
    if not _lifecycle_started:
        return
    _lifecycle_started = False
    if scheduler.running:
        scheduler.shutdown(wait=False)
    await tasks.cancel_all(timeout=5.0)
    logger.info("Unified Bot API post_shutdown complete.")


def build_application() -> Application:
    """Construct the PTB Application with every handler registered.

    Note: ``post_init`` and ``post_shutdown`` are driven explicitly by
    ``run_runner_bot()`` so they never execute twice when using the manual
    PTB lifecycle.
    """
    application = (
        Application.builder()
        .token(config.RUNNER_BOT_TOKEN)
        .concurrent_updates(True)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .build()
    )
    handlers.register(application)
    return application


async def run_runner_bot() -> None:
    """Run the unified Bot API application (polling or webhook mode)."""
    application = build_application()
    await application.initialize()
    try:
        await application.start()
        await post_init(application)

        if config.WEBHOOK_URL:
            webhook_url = config.WEBHOOK_URL.rstrip("/") + config.WEBHOOK_PATH
            await application.bot.set_webhook(
                url=webhook_url,
                allowed_updates=Update.ALL_TYPES,
                secret_token=config.WEBHOOK_SECRET or None,
            )
            logger.info("Unified Bot API webhook registered at %s", webhook_url)
        else:
            await application.updater.start_polling(
                allowed_updates=Update.ALL_TYPES,
                drop_pending_updates=False,
            )
            logger.info("Unified Bot API polling started.")

        await asyncio.Future()
    finally:
        logger.info("Unified Bot API adapter shutting down...")
        if application.updater and application.updater.running:
            await application.updater.stop()
        if application.running:
            await application.stop()
        await post_shutdown(application)
        await application.shutdown()
