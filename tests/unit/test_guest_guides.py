"""The rules of guest guides (tourism product T6): codes, preview addresses, report periods, retention,
totals of shown figures, the role matrix and the QR encoder's input. SYNTHETIC values only."""

from __future__ import annotations

import re

import pytest

from eye_of_ra.adapters.qr_codes import qr_code
from eye_of_ra.domain.guest_guides import (
    CODE,
    DEFAULT_REPORT_DAYS,
    REPORT_MAX_DAYS,
    SUPPRESS_BELOW,
    CountSource,
    Figure,
    Figures,
    GuestEvent,
    day_of,
    guide_url,
    is_code,
    kept_from,
    kept_until,
    loopback_origin,
    new_code,
    report_period,
)
from eye_of_ra.domain.tenancy import (
    MEMBER_ACTIONS,
    ROLE_PERMISSIONS,
    Action,
    InvalidInputError,
    Permission,
    Role,
)
from tests.qr_reader import read


def test_codes_are_128_random_bits_in_lower_case_base32() -> None:
    codes = {new_code() for _ in range(2000)}
    assert len(codes) == 2000
    assert all(CODE.fullmatch(code) and is_code(code) for code in codes)
    # every character of the alphabet appears, and no position is fixed (nothing sequential in a code)
    assert set("".join(codes)) == set("abcdefghijklmnopqrstuvwxyz234567")
    assert all(len({code[i] for code in codes}) > 16 for i in range(25))
    for wrong in (None, 5, "A" * 26, "a" * 25, "a" * 27, "a" * 25 + "1", "a" * 25 + "=", "a" * 25 + "\n"):
        assert not is_code(wrong)


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        ("http://127.0.0.1:8000", "http://127.0.0.1:8000"),
        ("http://127.0.0.1:8000/", "http://127.0.0.1:8000"),
        ("http://LOCALHOST:80", "http://localhost:80"),
        ("http://[::1]:8443", "http://[::1]:8443"),
    ],
)
def test_a_loopback_origin_is_accepted(origin: str, expected: str) -> None:
    assert loopback_origin(origin) == expected
    url = guide_url(origin, "a" * 26)
    assert url == f"{expected}/guide?x={'a' * 26}"


@pytest.mark.parametrize(
    "origin",
    [
        "https://127.0.0.1:8000",
        "http://127.0.0.1",
        "http://127.0.0.1:0",
        "http://127.0.0.1:99999",
        "http://example.com:8000",
        "http://127.0.0.2:8000",
        "http://user:pass@127.0.0.1:8000",
        "http://127.0.0.1:8000/x",
        "http://127.0.0.1:8000?x=1",
        "http://127.0.0.1:8000#x",
        "ftp://127.0.0.1:21",
        "http://[::2]:8000",
        "",
    ],
)
def test_any_other_origin_is_refused(origin: str) -> None:
    with pytest.raises(ValueError, match="guide origin"):
        loopback_origin(origin)


def test_a_guide_address_holds_a_code_only() -> None:
    with pytest.raises(ValueError, match="not a guide code"):
        guide_url("http://127.0.0.1:8000", "../portal")


def test_days_and_retention() -> None:
    assert day_of("2026-11-18T23:59:59Z") == "2026-11-18"
    assert kept_from("2026-11-18", 2) == "2026-11-17"
    assert kept_from("2026-11-18", 90) == "2026-08-21"
    assert kept_from("2024-03-01", 2) == "2024-02-29"
    # the last day a figure is kept is fixed by its own day (T6 review F2)
    assert kept_until("2026-11-18", 90) == "2027-02-15" and kept_until("2026-11-18", 2) == "2026-11-19"
    for days in (1, 0, 367):  # at least one ended day must be kept: reports show ended days only
        with pytest.raises(ValueError, match="retention"):
            kept_from("2026-11-18", days)
        with pytest.raises(ValueError, match="retention"):
            kept_until("2026-11-18", days)
    with pytest.raises(InvalidInputError):
        day_of("2026-13-01T00:00:00Z")
    with pytest.raises(InvalidInputError):  # Arabic-Indic digits are not a day (review I6)
        day_of("٢٠٢٦-11-18T00:00:00Z")


def test_report_periods_cover_ended_days_only() -> None:
    """T6 review F1: a report never includes the current day, so reading it again and again does not tell
    when events arrive."""
    today = "2026-11-18"
    assert report_period(None, None, today, 90) == ("2026-10-21", "2026-11-17")
    assert DEFAULT_REPORT_DAYS == 28
    assert report_period(None, None, today, 7) == ("2026-11-12", "2026-11-17")  # never older than kept
    assert report_period(None, None, today, 2) == ("2026-11-17", "2026-11-17")
    assert report_period("2026-11-17", "2026-11-17", today, 90) == ("2026-11-17", "2026-11-17")
    assert report_period("2026-08-21", "2026-11-17", today, 90) == ("2026-08-21", "2026-11-17")
    assert report_period("2026-08-18", "2026-11-17", today, 366) == ("2026-08-18", "2026-11-17")  # 92 days
    cases = [
        ("2026-11-18", "2026-11-18", 90, "to"),  # today has not ended
        ("2026-11-17", "2026-11-18", 90, "to"),
        ("2026-08-17", "2026-11-17", 366, "period"),  # 93 days
        ("2026-08-20", "2026-11-17", 90, "from"),  # older than kept
        ("2026-11-19", "2026-11-19", 90, "to"),  # the future
        ("2026-11-10", "2026-11-09", 90, "from"),  # backwards
        ("2026-11-10", None, 90, "period"),
        (None, "2026-11-10", 90, "period"),
        ("2026-02-29", "2026-03-01", 366, "from"),  # not a day of 2026
        ("2026-11-1", "2026-11-17", 90, "from"),
        (20261110, "2026-11-17", 90, "from"),
        ("٢٠٢٦-11-01", "2026-11-17", 90, "from"),
    ]
    for start, end, kept, field in cases:
        with pytest.raises(InvalidInputError) as raised:
            report_period(start, end, today, kept)
        assert raised.value.field == field, (start, end)
    assert REPORT_MAX_DAYS == 92


def test_totals_count_only_figures_shown() -> None:
    figures = Figures(
        start="2026-11-01",
        end="2026-11-18",
        kept_days=90,
        figures=(
            Figure("2026-11-17", "lnk_a", GuestEvent.OPENED, None, CountSource.SYNTHETIC, 12),
            Figure("2026-11-18", "lnk_a", GuestEvent.OPENED, None, CountSource.LOCAL_PREVIEW, 10),
            Figure("2026-11-18", "lnk_b", GuestEvent.OPENED, None, CountSource.SYNTHETIC, 30),
            Figure("2026-11-18", "lnk_c", GuestEvent.LANDMARK_VIEWED, "lm_x", CountSource.SYNTHETIC, 40),
        ),
    )
    assert figures.shown_openings == 52 and figures.guides_with_shown_openings == 2
    assert SUPPRESS_BELOW == 10


def test_only_an_administrator_manages_guides_and_viewers_see_no_figures() -> None:
    assert {role for role in Role if Permission.MANAGE_GUIDES in ROLE_PERMISSIONS[role]} == {Role.ADMIN}
    assert {role for role in Role if Permission.VIEW_FIGURES in ROLE_PERMISSIONS[role]} == {
        Role.ADMIN,
        Role.EDITOR,
    }
    assert MEMBER_ACTIONS[Action.GUIDE_APPROVED] is Permission.MANAGE_GUIDES
    assert MEMBER_ACTIONS[Action.GUIDE_WITHDRAWN] is Permission.MANAGE_GUIDES
    # no permission, action or state publishes anything
    names = " ".join([*(p.value for p in Permission), *(a.value for a in Action)])
    assert not re.search(r"publish|public", names)


def test_the_qr_encoder_takes_a_short_printable_address_only() -> None:
    url = guide_url("http://127.0.0.1:8000", new_code())
    made = qr_code(url)
    assert read(list(made.modules)) == url and made.error_level == "M" and made.version == 4
    for wrong in ("", "x" * 201, "http://127.0.0.1:8000/guide?x=é", "http://127.0.0.1:8000/\n"):
        with pytest.raises(ValueError, match="printable ASCII"):
            qr_code(wrong)
