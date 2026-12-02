"""Symmetric encryption helpers for sensitive user secrets (e.g. AI API keys).

Uses Fernet (AES-128-CBC + HMAC-SHA256) with a key derived from
``ENCRYPTION_KEY`` (if set) or ``BOT_TOKEN`` via SHA-256. Encrypted values
carry an ``enc:v1:`` prefix so legacy plaintext rows in MongoDB can be read
transparently and migrated on next write.
"""
from __future__ import annotations

import base64
import hashlib
import logging
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from quizbot.shared import config

logger = logging.getLogger(__name__)

_ENC_PREFIX = "enc:v1:"


def _get_fernet() -> Optional[Fernet]:
    secret = (
        getattr(config, "ENCRYPTION_KEY", None)
        or config.BOT_TOKEN
        or config.CREATOR_BOT_TOKEN
        or config.RUNNER_BOT_TOKEN
    )
    if not secret:
        return None
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    fernet_key = base64.urlsafe_b64encode(digest)
    return Fernet(fernet_key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt ``plaintext`` with Fernet, returning an ``enc:v1:`` token.

    If no encryption secret is configured, returns ``plaintext`` unchanged.
    Already-encrypted values are returned as-is.
    """
    if not plaintext or plaintext.startswith(_ENC_PREFIX):
        return plaintext
    fernet = _get_fernet()
    if fernet is None:
        return plaintext
    token = fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{_ENC_PREFIX}{token}"


def decrypt_secret(stored: str) -> str:
    """Decrypt an ``enc:v1:`` token, or return legacy plaintext unchanged."""
    if not stored or not stored.startswith(_ENC_PREFIX):
        return stored
    fernet = _get_fernet()
    if fernet is None:
        logger.warning("Cannot decrypt stored secret: no ENCRYPTION_KEY or BOT_TOKEN configured")
        return ""
    token = stored[len(_ENC_PREFIX):]
    try:
        return fernet.decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        logger.error("Failed to decrypt stored secret (key mismatch or corrupted ciphertext)")
        return ""
