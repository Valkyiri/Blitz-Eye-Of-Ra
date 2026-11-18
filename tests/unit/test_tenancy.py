"""Tenancy rules of the partner portal (tourism product T5, ``domain/tenancy.py``). SYNTHETIC values."""

from __future__ import annotations

import pytest

from eye_of_ra.domain.tenancy import (
    ITINERARY_ID,
    LAST_ADMIN,
    MAX_STOPS,
    NAME_MAX,
    ROLE_PERMISSIONS,
    TENANT_ID,
    USER_ID,
    ConflictError,
    ForbiddenError,
    InvalidInputError,
    Member,
    Permission,
    Role,
    TenantGrant,
    clean_name,
    clean_slug,
    clean_stops,
    clean_text,
    clean_website,
    ensure_admin_remains,
    is_id,
    new_id,
    require,
)

SUPPORTED = frozenset({"lm_great_sphinx", "lm_qaitbay_citadel", "lm_hatshepsut_temple"})


def test_the_role_matrix_is_conservative() -> None:
    assert ROLE_PERMISSIONS[Role.ADMIN] == frozenset(Permission)
    assert ROLE_PERMISSIONS[Role.EDITOR] == {
        Permission.VIEW_ORGANISATION,
        Permission.VIEW_MEMBERS,
        Permission.VIEW_CONTENT,
        Permission.EDIT_CONTENT,
        Permission.VIEW_FIGURES,  # T6: the organisation's own guest figures, aggregated, none below 10
    }
    assert ROLE_PERMISSIONS[Role.VIEWER] == {Permission.VIEW_ORGANISATION, Permission.VIEW_CONTENT}
    # only an administrator manages people, the profile and the audit log, and (T6) shows a guide to guests
    for permission in (
        Permission.MANAGE_MEMBERS,
        Permission.EDIT_PROFILE,
        Permission.VIEW_AUDIT,
        Permission.MANAGE_GUIDES,
    ):
        assert [role for role in Role if permission in ROLE_PERMISSIONS[role]] == [Role.ADMIN]


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("permission", list(Permission))
def test_require_refuses_exactly_what_the_matrix_does_not_grant(role: Role, permission: Permission) -> None:
    grant = TenantGrant("org_0000000000000000", "usr_0000000000000000", role)
    if permission in ROLE_PERMISSIONS[role]:
        require(grant, permission)
    else:
        with pytest.raises(ForbiddenError):
            require(grant, permission)


def test_identifiers_are_random_and_patterned() -> None:
    ids = {new_id("org") for _ in range(200)}
    assert len(ids) == 200 and all(is_id(TENANT_ID, value) for value in ids)
    assert is_id(USER_ID, new_id("usr")) and is_id(ITINERARY_ID, new_id("iti"))
    for forged in (
        "org_",
        "org_0000",
        "ORG_0000000000000000",
        "org_000000000000000g",
        "org_0000000000000000 ",
        7,
    ):
        assert not is_id(TENANT_ID, forged)


@pytest.mark.parametrize(
    ("value", "rule"),
    [
        (None, "must be text"),
        (5, "must be text"),
        ("bad\x00name", "control character"),
        ("bad" + chr(0x202E) + "name", "direction control"),
        ("bad" + chr(0x2066) + "name", "direction control"),
        # review finding M3: nothing invisible in a name (look-alike organisations)
        ("bad" + chr(0x200B) + "name", "invisible character"),
        ("bad" + chr(0x200C) + "name", "invisible character"),
        ("bad" + chr(0x200D) + "name", "invisible character"),
        ("bad" + chr(0xFEFF) + "name", "invisible character"),
        ("bad" + chr(0x00AD) + "name", "invisible character"),
        ("bad" + chr(0x2028) + "name", "invisible character"),
        ("bad" + chr(0x2029) + "name", "invisible character"),
        ("bad" + chr(0xE000) + "name", "invisible character"),
        ("bad" + chr(0x0378) + "name", "invisible character"),
        # post-fix review: default-ignorable and blank-looking characters, odd spaces, doubled spaces
        ("bad" + chr(0x034F) + "name", "invisible character"),
        ("bad" + chr(0xFE0F) + "name", "invisible character"),
        ("bad" + chr(0x180B) + "name", "invisible character"),
        ("bad" + chr(0x3164) + "name", "invisible character"),
        ("bad" + chr(0x2800) + "name", "invisible character"),
        ("bad" + chr(0x16FE4) + "name", "invisible character"),
        ("bad" + chr(0x1D159) + "name", "invisible character"),
        ("bad" + chr(0xE0041) + "name", "invisible character"),
        ("bad" + chr(0xA0) + "name", "space other than the ordinary one"),
        ("bad" + chr(0x3000) + "name", "space other than the ordinary one"),
        ("bad  name", "two spaces in a row"),
        ("   ", "is required"),
        ("x" * (NAME_MAX + 1), "longer than"),
    ],
)
def test_names_refuse_what_cannot_be_shown_safely(value: object, rule: str) -> None:
    with pytest.raises(InvalidInputError, match=rule):
        clean_name(value)


def test_text_is_normalised_and_kept_as_typed() -> None:
    assert (
        clean_name("  Cafe" + chr(0x301) + " <b>Tours</b>  ") == "Caf" + chr(0xE9) + " <b>Tours</b>"
    )  # markup stays text; shown as text
    assert clean_text("line one\nline two", "note", 100, required=False) == "line one\nline two"
    with pytest.raises(InvalidInputError, match="one line"):
        clean_name("two\nlines")


def test_running_text_keeps_the_joiners_some_scripts_need() -> None:
    joined = "a" + chr(0x200C) + "b" + chr(0x200D) + "c"
    assert clean_text(joined, "note", 100, required=False) == joined
    for code in (0x200B, 0xFEFF, 0x2028, 0xE000):
        with pytest.raises(InvalidInputError, match="invisible character"):
            clean_text("a" + chr(code) + "b", "note", 100, required=False)
    with pytest.raises(InvalidInputError, match="invisible character"):
        clean_text(joined, "title", 100, required=True, joiners=False)


@pytest.mark.parametrize(
    "website",
    [
        "http://example.invalid",
        "javascript:alert(1)",
        "data:text/html,x",
        "https://user:pw@example.invalid",
        "https://",
    ],
)
def test_a_website_is_an_https_address_without_credentials(website: str) -> None:
    with pytest.raises(InvalidInputError):
        clean_website(website)
    assert clean_website("") == ""
    assert clean_website("https://example.invalid/tours?x=1") == "https://example.invalid/tours?x=1"


@pytest.mark.parametrize(
    "stops",
    [
        [],
        ["lm_great_sphinx", "lm_great_sphinx"],
        ["lm_karnak_temple"],  # in the registry, not served
        ["LM_GREAT_SPHINX"],
        ["lm_great_sphinx"] * (MAX_STOPS + 1),
        "lm_great_sphinx",
        [1],
    ],
)
def test_stops_are_distinct_supported_landmarks(stops: object) -> None:
    with pytest.raises(InvalidInputError):
        clean_stops(stops, SUPPORTED)
    assert clean_stops(["lm_qaitbay_citadel", "lm_great_sphinx"], SUPPORTED) == (
        "lm_qaitbay_citadel",
        "lm_great_sphinx",
    )


@pytest.mark.parametrize("slug", ["", "-a", "a-", "A", "a b", "a_b", "x" * 41, "../x", 3])
def test_slugs_are_short_lower_case_words(slug: object) -> None:
    with pytest.raises(InvalidInputError):
        clean_slug(slug)
    assert clean_slug("giza-morning-2") == "giza-morning-2"


def _members(*roles: Role, suspended: frozenset[int] = frozenset()) -> list[Member]:
    return [
        Member("org_0000000000000000", f"usr_{index:016x}", "x", role, "t", active=index not in suspended)
        for index, role in enumerate(roles)
    ]


def test_an_organisation_always_keeps_an_administrator() -> None:
    one_admin = _members(Role.ADMIN, Role.EDITOR)
    for new_role in (None, Role.EDITOR, Role.VIEWER):
        with pytest.raises(ConflictError) as raised:
            ensure_admin_remains(one_admin, one_admin[0].user_id, new_role)
        assert raised.value.kind == LAST_ADMIN
    ensure_admin_remains(one_admin, one_admin[0].user_id, Role.ADMIN)
    ensure_admin_remains(one_admin, one_admin[1].user_id, None)
    two_admins = _members(Role.ADMIN, Role.ADMIN)
    ensure_admin_remains(two_admins, two_admins[0].user_id, None)


def test_a_suspended_administrator_does_not_count() -> None:
    """Review finding L3: the last active administrator cannot step down beside a suspended one."""
    members = _members(Role.ADMIN, Role.ADMIN, suspended=frozenset({1}))
    for new_role in (None, Role.EDITOR):
        with pytest.raises(ConflictError) as raised:
            ensure_admin_remains(members, members[0].user_id, new_role)
        assert raised.value.kind == LAST_ADMIN
    ensure_admin_remains(members, members[1].user_id, None)  # the suspended one may go
