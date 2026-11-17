"""The deterministic development identity of the partner portal (tourism product T5, D-044; D-Q34 OPEN).

A development token is ``dev1.<payload>.<signature>``: the payload is a small JSON object in base64url
(audience, user id, session generation, issue and expiry times, a random token id) and the signature is
HMAC-SHA256 over ``dev1.<payload>`` with a secret the operator sets in the environment. Tokens are issued
only by the command line (``eye-of-ra portal-dev-token``) on the machine that holds the secret: no HTTP route
issues one, logs a user in or accepts a password.

This is **not production authentication**. It identifies fictional development users so that tenant isolation
can be tested end to end. A production design (D-Q34, D-Q42) needs an identity provider, real sessions or
OIDC tokens, key rotation, revocation lists and a security review; none of that is claimed here.

What a token alone never does: grant a tenant, a role or operator rights. It names a user and the session
generation it was issued for; the store decides the rest on every request. Raising a user's session
generation (when the user is suspended) voids every token issued before.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
from typing import Any, Final

from eye_of_ra.domain.tenancy import USER_ID, Principal, UnauthenticatedError, is_id

PREFIX: Final = "dev1"
AUDIENCE: Final = "eye-of-ra-portal-dev"
MIN_SECRET_BYTES: Final = 32
MAX_TOKEN_CHARS: Final = 1024
CLOCK_SKEW_SECONDS: Final = 60
_FIELDS: Final = frozenset({"aud", "sub", "ver", "iat", "exp", "jti"})


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(text: str) -> bytes:
    if not text or any(
        char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for char in text
    ):
        raise UnauthenticatedError("token encoding")
    try:
        data = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError) as exc:
        raise UnauthenticatedError("token encoding") from exc
    # one spelling per value: base64 lets the last character's unused bits vary (T5 final security review)
    if _encode(data) != text:
        raise UnauthenticatedError("token encoding")
    return data


def _signature(secret: bytes, signed: str) -> bytes:
    return hmac.new(secret, signed.encode("ascii"), hashlib.sha256).digest()


def _check_secret(secret: bytes) -> None:
    if len(secret) < MIN_SECRET_BYTES:
        raise ValueError(f"the development secret must be at least {MIN_SECRET_BYTES} bytes")


def issue(secret: bytes, user_id: str, session_version: int, *, now: int, minutes: int) -> str:
    """A token for ``user_id`` valid for ``minutes`` from ``now`` (seconds since the epoch)."""
    _check_secret(secret)
    if not is_id(USER_ID, user_id) or session_version < 1 or minutes < 1:
        raise ValueError("a token needs a user id, a session generation and a positive lifetime")
    payload = {
        "aud": AUDIENCE,
        "sub": user_id,
        "ver": session_version,
        "iat": now,
        "exp": now + minutes * 60,
        "jti": secrets.token_hex(8),
    }
    body = _encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signed = f"{PREFIX}.{body}"
    return f"{signed}.{_encode(_signature(secret, signed))}"


def verify(secret: bytes, token: object, *, now: int, max_minutes: int) -> Principal:
    """The principal a token names, or ``UnauthenticatedError`` for anything else: another format, a signature
    made with another secret, a changed payload, another audience, a token not yet valid, expired, or issued
    for longer than ``max_minutes``. The signature is compared in constant time before the payload is read."""
    _check_secret(secret)
    if (
        not isinstance(token, str)
        or not token.isascii()  # (T5 final security review)
        or len(token) > MAX_TOKEN_CHARS
        or token.count(".") != 2  # noqa: PLR2004
    ):
        raise UnauthenticatedError("token format")
    prefix, body, signature = token.split(".")
    if prefix != PREFIX:
        raise UnauthenticatedError("token format")
    if not hmac.compare_digest(_decode(signature), _signature(secret, f"{prefix}.{body}")):
        raise UnauthenticatedError("token signature")
    try:
        payload: Any = json.loads(_decode(body))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UnauthenticatedError("token payload") from exc
    if not isinstance(payload, dict) or set(payload) != _FIELDS or payload["aud"] != AUDIENCE:
        raise UnauthenticatedError("token payload")
    user_id, version = payload["sub"], payload["ver"]
    issued, expires = payload["iat"], payload["exp"]
    numbers = (version, issued, expires)
    if not is_id(USER_ID, user_id) or not all(type(value) is int for value in numbers) or version < 1:
        raise UnauthenticatedError("token payload")
    if issued > now + CLOCK_SKEW_SECONDS or expires <= now or expires - issued > max_minutes * 60:
        raise UnauthenticatedError("token lifetime")
    return Principal(user_id=user_id, session_version=version)
