# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Encryption: AES-256-GCM, with a key from the passcode and the setup code (PBKDF2-SHA256)."""

from __future__ import annotations

import hashlib
import hmac
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .home import SidonError

ITERATIONS = 600_000


class WrongSecret(SidonError):
    """The key does not open the data."""


def derive(passcode: str, code: str, salt: bytes, iterations: int = ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", f"{passcode}:{code}".encode(), salt, iterations, dklen=32)


def seal(key: bytes, data: bytes, label: bytes = b"") -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, label)


def unseal(key: bytes, data: bytes, label: bytes = b"") -> bytes:
    try:
        return AESGCM(key).decrypt(data[:12], data[12:], label)
    except (InvalidTag, ValueError) as exc:
        raise WrongSecret("The passcode or the setup code is wrong, or the file is damaged.") from exc


def tag(key: bytes, *parts: bytes) -> str:
    return hmac.new(key, b"\0".join(parts), hashlib.sha256).hexdigest()[:40]
