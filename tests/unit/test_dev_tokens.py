"""The development identity of the partner portal (tourism product T5, ``domain/dev_tokens.py``).

SYNTHETIC secrets and user ids. These tokens are a development seam, not production authentication; the
tests check that a token is refused unless it is exactly what the secret's holder issued, now."""

from __future__ import annotations

import base64
import json

import pytest

from eye_of_ra.domain.dev_tokens import AUDIENCE, MIN_SECRET_BYTES, issue, verify
from eye_of_ra.domain.tenancy import Principal, UnauthenticatedError

SECRET = b"s" * MIN_SECRET_BYTES
OTHER = b"o" * MIN_SECRET_BYTES
USER = "usr_00112233445566aa"
NOW = 1_800_000_000


def _token(**changes: object) -> str:
    return issue(SECRET, USER, 1, now=NOW, minutes=30) if not changes else _forged(changes)


def _forged(changes: dict[str, object], secret: bytes = SECRET) -> str:
    """A token signed with ``secret`` over a payload with ``changes`` (to test the checks after the
    signature: as if the secret had leaked)."""
    import hashlib  # noqa: PLC0415
    import hmac  # noqa: PLC0415

    payload = {"aud": AUDIENCE, "sub": USER, "ver": 1, "iat": NOW, "exp": NOW + 1800, "jti": "00"}
    payload.update(changes)
    payload = {key: value for key, value in payload.items() if value is not None}
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
    signed = f"dev1.{body}"
    signature = base64.urlsafe_b64encode(hmac.new(secret, signed.encode(), hashlib.sha256).digest()).rstrip(
        b"="
    )
    return f"{signed}.{signature.decode()}"


def test_a_token_names_its_user_and_session_generation() -> None:
    assert verify(SECRET, _token(), now=NOW + 60, max_minutes=60) == Principal(USER, 1)
    assert issue(SECRET, USER, 1, now=NOW, minutes=30) != issue(
        SECRET, USER, 1, now=NOW, minutes=30
    )  # token id


@pytest.mark.parametrize(
    "token",
    [
        None,
        "",
        "dev1",
        "dev1..",
        "dev2.e30.e30",
        "dev1.e30.e30.e30",
        "Bearer dev1.e30.e30",
        "x" * 2000,
        "dev1.!!!.e30",
    ],
)
def test_anything_that_is_not_a_token_is_refused(token: object) -> None:
    with pytest.raises(UnauthenticatedError):
        verify(SECRET, token, now=NOW, max_minutes=60)


def test_a_token_from_another_secret_or_with_a_changed_payload_is_refused() -> None:
    with pytest.raises(UnauthenticatedError, match="signature"):
        verify(OTHER, _token(), now=NOW, max_minutes=60)
    prefix, body, signature = _token().split(".")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    payload["sub"] = "usr_ffffffffffffffff"  # another user
    forged_body = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
    with pytest.raises(UnauthenticatedError, match="signature"):
        verify(SECRET, f"{prefix}.{forged_body}.{signature}", now=NOW, max_minutes=60)


@pytest.mark.parametrize(
    "changes",
    [
        {"aud": "another-audience"},
        {"sub": "org_00112233445566aa"},
        {"ver": 0},
        {"ver": "1"},
        {"ver": True},
        {"iat": NOW + 3600},  # issued in the future
        {"exp": NOW - 1},  # expired
        {"exp": NOW + 61 * 60},  # longer than allowed
        {"jti": None},  # a missing field
        {"role": "admin"},  # an extra claim: a token never carries a role
        {"tenant": "org_00112233445566aa"},  # nor a tenant
    ],
)
def test_a_signed_token_is_still_refused_when_its_claims_break_a_rule(changes: dict[str, object]) -> None:
    with pytest.raises(UnauthenticatedError):
        verify(SECRET, _forged(changes), now=NOW, max_minutes=60)


def test_short_secrets_and_bad_requests_are_refused_when_issuing() -> None:
    with pytest.raises(ValueError, match="at least"):
        issue(b"short", USER, 1, now=NOW, minutes=5)
    for user, version, minutes in (("bob", 1, 5), (USER, 0, 5), (USER, 1, 0)):
        with pytest.raises(ValueError, match="needs"):
            issue(SECRET, user, version, now=NOW, minutes=minutes)
    with pytest.raises(ValueError, match="at least"):
        verify(b"short", _token(), now=NOW, max_minutes=60)


def test_a_token_has_one_spelling_and_only_ascii() -> None:
    """T5 final security review (F7, F8): base64 lets the last character of the signature vary in its unused
    bits; only the spelling the service writes is accepted. Text outside ASCII is refused, never an error."""
    token = _token()
    prefix, body, signature = token.split(".")
    assert verify(SECRET, token, now=NOW + 60, max_minutes=60) == Principal(USER, 1)
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    same_bytes = [
        f"{signature[:-1]}{char}"
        for char in alphabet
        if char != signature[-1]
        and base64.urlsafe_b64decode(f"{signature[:-1]}{char}=") == base64.urlsafe_b64decode(f"{signature}=")
    ]
    assert same_bytes  # the other spellings exist
    for spelling in same_bytes:
        with pytest.raises(UnauthenticatedError):
            verify(SECRET, f"{prefix}.{body}.{spelling}", now=NOW + 60, max_minutes=60)
    for hostile in (f"{prefix}.{body}\u00e9.{signature}", f"{prefix}.{body}.{signature}\u0661"):
        with pytest.raises(UnauthenticatedError):
            verify(SECRET, hostile, now=NOW + 60, max_minutes=60)
