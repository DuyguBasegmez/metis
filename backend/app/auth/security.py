"""Owner: C. Password hashing, session tokens and input rules. No I/O except the thread hop.

Password rules follow NIST SP 800-63B: a length range, no composition rules, Unicode allowed and
NFKC-normalized before hashing, and a refusal of common, repetitive, sequential or email-derived
passwords. Email syntax is checked by `email-validator` (RFC 5322 / 6531, IDNA), not a regex.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import unicodedata
from functools import lru_cache
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from email_validator import EmailNotValidError, validate_email

# argon2-cffi defaults: argon2id, RFC 9106 low-memory profile (t=3, m=64 MiB, p=4).
_hasher = PasswordHasher()
# Each hash takes 64 MiB: bound how many run at once so a burst of logins cannot exhaust memory.
_hash_slots = asyncio.Semaphore(4)

PASSWORD_MIN = 8
PASSWORD_MAX = 128  # long enough for passphrases, short enough to bound hashing work
EMAIL_MAX = 254
EMAIL_LOCAL_MAX = 64  # RFC 5321 4.5.3.1.1

_COMMON = frozenset(
    line.strip() for line in (Path(__file__).with_name("common_passwords.txt")).read_text("utf-8").splitlines()
    if line.strip() and not line.startswith("#")
)
_SEQUENCES = ("0123456789", "abcdefghijklmnopqrstuvwxyz", "qwertyuiop", "asdfghjkl", "zxcvbnm")


class InvalidInput(ValueError):
    """User input that breaks a rule; the message is safe to show."""


def normalize_email(raw: str) -> str:
    """Canonical lower-case address, or InvalidInput. No DNS lookup (offline, and no timing oracle)."""
    candidate = (raw or "").strip()
    if not candidate or len(candidate) > EMAIL_MAX:
        raise InvalidInput("Geçerli bir e-posta adresi gir.")
    try:
        info = validate_email(candidate, check_deliverability=False)
    except EmailNotValidError:
        raise InvalidInput("Geçerli bir e-posta adresi gir.")
    email = info.normalized.lower()
    if len(email) > EMAIL_MAX or len(info.local_part) > EMAIL_LOCAL_MAX:
        raise InvalidInput("Geçerli bir e-posta adresi gir.")
    return email


def normalize_password(password: str) -> str:
    """NFKC, so the same password typed on different keyboards/IMEs hashes the same."""
    return unicodedata.normalize("NFKC", password or "")


def _is_sequential(p: str) -> bool:
    return any(p in seq or p in seq[::-1] for seq in _SEQUENCES)


def check_password(password: str, email: str | None = None) -> None:
    """Rules for a NEW password. `password` must already be NFKC-normalized."""
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise InvalidInput(f"Şifre {PASSWORD_MIN}–{PASSWORD_MAX} karakter olmalı.")
    if not password.strip():
        raise InvalidInput("Şifre sadece boşluktan oluşamaz.")
    low = password.lower()
    if low in _COMMON or len(set(low)) <= 2 or _is_sequential(low):
        raise InvalidInput("Bu şifre çok kolay tahmin edilir. Daha uzun ya da daha az bilinen bir şifre seç.")
    if email:
        local = email.split("@", 1)[0]
        if low == email or (len(local) >= 4 and local in low):
            raise InvalidInput("Şifre e-posta adresini içermemeli.")


async def hash_password(password: str) -> str:
    # argon2 is deliberately slow; never run it on the event loop.
    async with _hash_slots:
        return await asyncio.to_thread(_hasher.hash, password)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


async def verify_password(stored_hash: str | None, password: str) -> bool:
    """Constant work whether or not the account exists: an unknown email checks a dummy hash."""

    def run() -> bool:
        try:
            ok = _hasher.verify(stored_hash or _dummy_hash(), password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
        return ok and stored_hash is not None

    async with _hash_slots:
        return await asyncio.to_thread(run)


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def new_token() -> str:
    return secrets.token_urlsafe(32)  # 256 bits


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
