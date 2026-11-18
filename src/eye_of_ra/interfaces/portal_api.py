"""The partner portal's HTTP routes, ``/v1/portal/...`` (tourism product T5, contract 1.4.0; D-044; guest
guides and figures added by tourism product T6, contract 1.5.0, D-045).

Development only. The portal is off unless ``EYE_OF_RA_PORTAL_IDENTITY=fake`` with its secret and store; off,
every portal address answers 404 ``not_found`` like an unknown address. On, a request carries
``Authorization: Bearer <development token>``. A gate in front of the routes (``PortalGateMiddleware``)
decides before any body is read or parsed (review finding L2): the portal is on, the token is valid
(signature, audience, lifetime), the caller is within its per-minute limits (D-Q34's per-client limits) and
its account is active at the token's session generation. The service then authorises everything else from
the store, inside each operation's own transaction. No route issues a token, signs anyone in or accepts a
password; no cookie is read, so no browser sends a credential on its own (no cross-site request forgery),
and the host guard of ``serve`` also refuses changes marked as coming from another site.

Errors never tell one tenant about another: a missing, foreign or malformed identifier is the same 404 as an
unknown address, and no detail carries client input, a path or an exception text.

The public tourist routes are untouched and need no account.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Annotated, Any, Final

import anyio
from fastapi import FastAPI, Header, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from eye_of_ra.adapters.qr_codes import qr_code
from eye_of_ra.application.portal import MeView, OrganisationView, PortalService
from eye_of_ra.domain.dev_tokens import verify
from eye_of_ra.domain.guest_guides import SUPPRESS_BELOW, Figure, Figures, Guide, QrCode
from eye_of_ra.domain.tenancy import (
    DESCRIPTION_MAX,
    LABEL_MAX,
    MAX_COUNTER,
    MAX_STOPS,
    NAME_MAX,
    NOTE_MAX,
    TITLE_MAX,
    WEBSITE_MAX,
    AuditRecord,
    BrandedLink,
    ConflictError,
    ForbiddenError,
    InvalidInputError,
    Itinerary,
    Member,
    NotFoundError,
    Organisation,
    OrganisationSuspendedError,
    PortalError,
    Principal,
    UnauthenticatedError,
)
from eye_of_ra.interfaces.admission import receive_within
from eye_of_ra.interfaces.api_errors import (
    CONFLICT,
    CONFLICT_DETAILS,
    FORBIDDEN,
    FORBIDDEN_DETAIL,
    INVALID_REQUEST,
    NOT_FOUND,
    ORGANISATION_SUSPENDED,
    ORGANISATION_SUSPENDED_DETAIL,
    PORTAL_UNAVAILABLE,
    PORTAL_UNAVAILABLE_DETAIL,
    RATE_LIMITED,
    RATE_LIMITED_DETAIL,
    UNAUTHENTICATED,
    UNAUTHENTICATED_DETAIL,
    ApiError,
    ErrorResponse,
    FieldErrorOut,
    error_response,
    routed_path,
)

logger = logging.getLogger("eye_of_ra.portal")

PORTAL_PREFIX: Final = "/v1/portal"
PORTAL_TAG: Final = "portal"
MAX_BODY_BYTES: Final = 16 * 1024
BODY_SECONDS: Final = 10.0
"""A portal request's body (at most 16 KiB) must arrive within this time, so that slow bodies cannot hold
the service's connections (post-fix review N1)."""
NOT_FOUND_DETAIL: Final = "There is nothing at this address."
_UNSAFE: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_PRINCIPAL_KEY: Final = "portal_principal"


AuthorizationHeader = Annotated[
    str | None, Header(alias="Authorization", description="`Bearer <development token>`")
]
"""The development token of the caller; no cookie or other credential is read."""


def _documented(description: str) -> dict[str, Any]:
    return {"model": ErrorResponse, "description": description}


PORTAL_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status.HTTP_401_UNAUTHORIZED: _documented("No valid development token (`unauthenticated`)."),
    status.HTTP_403_FORBIDDEN: _documented(
        "The caller's role does not allow it (`forbidden`), the organisation is suspended "
        "(`organisation_suspended`), or a change came from another site (`cross_site_request`)."
    ),
    status.HTTP_404_NOT_FOUND: _documented(
        "Nothing at this address for this caller (`not_found`): missing, foreign or malformed identifiers, "
        "or the portal is off. Indistinguishable on purpose."
    ),
    status.HTTP_409_CONFLICT: _documented("Valid, but not applicable now (`conflict`)."),
    status.HTTP_413_CONTENT_TOO_LARGE: _documented("The body is larger than 16 KiB (`request_too_large`)."),
    status.HTTP_422_UNPROCESSABLE_CONTENT: _documented("A field breaks a rule (`invalid_request`)."),
    status.HTTP_429_TOO_MANY_REQUESTS: _documented("Too many requests from this caller (`rate_limited`)."),
    status.HTTP_503_SERVICE_UNAVAILABLE: _documented(
        "The portal's store, or the catalogue an itinerary is checked against, is unavailable "
        "(`portal_unavailable`, `pipeline_unavailable`)."
    ),
}


# ----- request bodies: closed shapes; text is checked again by the domain ---------------------------------

_CLOSED = ConfigDict(extra="forbid", str_strip_whitespace=False)


class ProfileIn(BaseModel):
    model_config = _CLOSED
    display_name: str | None = Field(default=None, max_length=NAME_MAX * 2)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX * 2)
    website: str | None = Field(default=None, max_length=WEBSITE_MAX * 2)
    expected_version: int = Field(
        ge=1, le=MAX_COUNTER, description="The version you edited; a later change makes this a conflict."
    )


class MemberIn(BaseModel):
    model_config = _CLOSED
    role: str = Field(max_length=16, description="`admin`, `editor` or `viewer`.")


class ItineraryIn(BaseModel):
    model_config = _CLOSED
    title: str = Field(max_length=TITLE_MAX * 2)
    note: str = Field(
        default="", max_length=NOTE_MAX * 2, description="Business-written; never a cited source."
    )
    stops: list[str] = Field(max_length=MAX_STOPS * 2, description="Landmark ids in the curator's order.")
    expected_version: int | None = Field(
        default=None, ge=1, le=MAX_COUNTER, description="Required to change an itinerary."
    )


class LinkIn(BaseModel):
    model_config = _CLOSED
    slug: str = Field(max_length=80)
    label: str = Field(max_length=LABEL_MAX * 2)
    itinerary_id: str | None = Field(default=None, max_length=40)
    expected_version: int | None = Field(
        default=None, ge=1, le=MAX_COUNTER, description="Required to change a link."
    )


class GuideIn(BaseModel):
    """An administrator's decision about a link's guest guide (T6). Approval names the versions approved."""

    model_config = _CLOSED
    status: str = Field(
        max_length=16, description="`preview` (approve for the local preview) or `disabled` (withdraw)."
    )
    link_version: int | None = Field(
        default=None, ge=1, le=MAX_COUNTER, description="The link version approved; required for `preview`."
    )
    itinerary_version: int | None = Field(
        default=None,
        ge=1,
        le=MAX_COUNTER,
        description="The version of the link's itinerary approved; required for `preview`.",
    )


class OperatorOrganisationIn(BaseModel):
    model_config = _CLOSED
    display_name: str = Field(max_length=NAME_MAX * 2)
    admin_user_id: str = Field(
        max_length=40, description="An existing development user; never an invitation."
    )


class StatusIn(BaseModel):
    model_config = _CLOSED
    status: str = Field(max_length=16, description="`active` or `suspended`.")


# ----- responses ----------------------------------------------------------------------------------------


class MyOrganisationOut(BaseModel):
    tenant_id: str
    display_name: str
    status: str
    role: str


class MeOut(BaseModel):
    """The caller and their memberships; nothing about any other user or organisation."""

    user_id: str
    display_name: str
    is_operator: bool
    organisations: list[MyOrganisationOut]
    development_identity: bool = Field(
        default=True, description="Always true: a development token, not production authentication."
    )


class OrganisationOut(BaseModel):
    tenant_id: str
    display_name: str
    description: str
    website: str
    status: str
    version: int
    created_at: str
    updated_at: str
    role: str = Field(description="The caller's role in it.")


class MemberOut(BaseModel):
    user_id: str
    display_name: str
    role: str
    created_at: str


class ItineraryOut(BaseModel):
    itinerary_id: str
    title: str
    note: str
    note_kind: str = Field(
        default="business_written",
        description="The note is the organisation's own text: it is labelled so, and never a cited source.",
    )
    stops: list[str]
    version: int
    updated_at: str
    status: str = Field(default="draft", description="Always `draft`: guests see nothing before T6.")


class LinkOut(BaseModel):
    link_id: str
    slug: str
    label: str
    itinerary_id: str | None
    version: int
    updated_at: str
    status: str = Field(
        default="draft", description="Always `draft`: no public address answers it before T6."
    )


class GuideOut(BaseModel):
    """A branded link's guest guide (T6): what guests may see of it on the local preview. Never published."""

    link_id: str
    status: str = Field(
        description="`draft` (never approved), `preview` (approved and unchanged: guests on this machine can "
        "open it), `changed` (edited since its approval: guests see nothing until it is approved again) or "
        "`disabled` (withdrawn)."
    )
    guest_url: str | None = Field(
        description="The local preview address (a loopback address of this machine), once approved; never "
        "a public address."
    )
    approved_at: str | None
    approved_by: str | None
    approved_link_version: int | None
    approved_itinerary_version: int | None
    version: int = Field(description="The number of approvals and withdrawals; 0 before the first.")
    publication: str = Field(
        default="not_available",
        description="Always `not_available`: nothing is published to the public in T6 (D-045, D-Q45).",
    )


class QrOut(BaseModel):
    """A guide's QR code as modules (T6). It holds the local preview address and nothing else."""

    link_id: str
    url: str = Field(description="The text the code holds: the guide's local preview address.")
    version: int = Field(description="The QR version (size 17 + 4 x version modules).")
    error_correction: str = Field(description="Always `M`.")
    size: int
    quiet_zone: int = Field(default=4, description="Light modules to leave around the code.")
    modules: list[str] = Field(description="Rows from the top; `1` is a dark module. Without the quiet zone.")


class FigureOut(BaseModel):
    day: str = Field(description="A UTC day, YYYY-MM-DD.")
    link_id: str
    event: str = Field(description="`opened` (the guide was opened) or `landmark_viewed` (a place of it).")
    landmark_id: str | None
    source: str = Field(
        description="`synthetic` (made up on the command line) or `local_preview` (counted on this machine "
        "during development). Neither describes tourists."
    )
    count: int = Field(ge=SUPPRESS_BELOW, description="Never below 10: smaller figures are not shown.")


class FiguresOut(BaseModel):
    """The organisation's own guest figures (T6). Counts of openings and opened places, never of people; a
    figure below 10 is not shown, and nothing in a report tells it from no figure at all. Reports cover days
    that have ended. A member who also sends events to a guide can work out a small figure of it: suppression
    alone does not resist that (D-Q45)."""

    first_day: str
    last_day: str
    kept_days: int = Field(description="Figures older than this many days are deleted (D-Q45: provisional).")
    shown_from: int = Field(default=SUPPRESS_BELOW, description="The smallest figure shown.")
    complete: bool = Field(description="False when the period held more figures than one report returns.")
    figures: list[FigureOut]
    shown_openings: int = Field(
        description="The sum of the openings shown; hidden figures are not in it, so a report alone gives "
        "none of them away."
    )
    guides_with_shown_openings: int
    kind: str = Field(
        default="synthetic_and_local_preview",
        description="Always `synthetic_and_local_preview`: no figure of T6 describes tourists.",
    )


class AuditOut(BaseModel):
    seq: int = Field(description="This organisation's own record number, from 1; never shared with another.")
    at: str
    actor_user_id: str | None = Field(description="`null`: the platform's command line.")
    action: str
    object_type: str
    object_id: str
    fields: list[str] = Field(description="The names of the fields that changed; never their values.")
    value: str | None = Field(
        default=None,
        description="The new role or status of a membership, account or organisation change; never business "
        "content.",
    )


class EnrolledOut(BaseModel):
    """What the platform operator learns from an enrolment: nothing about the organisation's other members."""

    tenant_id: str
    user_id: str
    role: str
    created_at: str


class OperatorOrganisationOut(BaseModel):
    """What a platform operator sees of an organisation: its name and status, not its content."""

    tenant_id: str
    display_name: str
    status: str
    created_at: str


def _organisation_out(view: OrganisationView) -> OrganisationOut:
    org = view.organisation
    return OrganisationOut(
        tenant_id=org.tenant_id,
        display_name=org.display_name,
        description=org.description,
        website=org.website,
        status=org.status.value,
        version=org.version,
        created_at=org.created_at,
        updated_at=org.updated_at,
        role=view.role.value,
    )


def _member_out(member: Member) -> MemberOut:
    return MemberOut(
        user_id=member.user_id,
        display_name=member.display_name,
        role=member.role.value,
        created_at=member.created_at,
    )


def _itinerary_out(itinerary: Itinerary) -> ItineraryOut:
    return ItineraryOut(
        itinerary_id=itinerary.itinerary_id,
        title=itinerary.title,
        note=itinerary.note,
        stops=list(itinerary.stops),
        version=itinerary.version,
        updated_at=itinerary.updated_at,
    )


def _link_out(link: BrandedLink) -> LinkOut:
    return LinkOut(
        link_id=link.link_id,
        slug=link.slug,
        label=link.label,
        itinerary_id=link.itinerary_id,
        version=link.version,
        updated_at=link.updated_at,
    )


def _audit_out(record: AuditRecord) -> AuditOut:
    return AuditOut(
        seq=record.seq,
        at=record.at,
        actor_user_id=record.actor_user_id,
        action=record.action,
        object_type=record.object_type,
        object_id=record.object_id,
        fields=list(record.fields),
        value=record.value,
    )


def _guide_out(guide: Guide, address: str | None) -> GuideOut:
    return GuideOut(
        link_id=guide.link_id,
        status=guide.status.value,
        guest_url=address,
        approved_at=guide.approved_at,
        approved_by=guide.approved_by,
        approved_link_version=guide.approved_link_version,
        approved_itinerary_version=guide.approved_itinerary_version,
        version=guide.version,
    )


def _figure_out(item: Figure) -> FigureOut:
    return FigureOut(
        day=item.day,
        link_id=item.link_id,
        event=item.event.value,
        landmark_id=item.landmark_id,
        source=item.source.value,
        count=item.count,
    )


def _figures_out(found: Figures) -> FiguresOut:
    return FiguresOut(
        first_day=found.start,
        last_day=found.end,
        kept_days=found.kept_days,
        complete=found.complete,
        figures=[_figure_out(item) for item in found.figures],
        shown_openings=found.shown_openings,
        guides_with_shown_openings=found.guides_with_shown_openings,
    )


def _operator_out(org: Organisation) -> OperatorOrganisationOut:
    return OperatorOrganisationOut(
        tenant_id=org.tenant_id,
        display_name=org.display_name,
        status=org.status.value,
        created_at=org.created_at,
    )


# ----- per-client limits (D-Q34) -----------------------------------------------------------------------


class PortalLimiter:
    """Requests and changes per authenticated user in fixed one-minute windows, in this process's memory.
    Keys are verified user ids only, so memory is bounded by the number of real development users."""

    def __init__(
        self, per_minute: int, writes_per_minute: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._per_minute = per_minute
        self._writes = writes_per_minute
        self._clock = clock
        self._lock = threading.Lock()
        self._windows: dict[str, tuple[int, int, int]] = {}

    def admit(self, user_id: str, *, write: bool) -> int | None:
        """``None`` when admitted; else the seconds until the next window."""
        now = self._clock()
        window = int(now // 60)
        with self._lock:
            start, count, writes = self._windows.get(user_id, (window, 0, 0))
            if start != window:
                start, count, writes = window, 0, 0
            if count >= self._per_minute or (write and writes >= self._writes):
                return max(1, int(60 - now % 60))
            self._windows[user_id] = (start, count + 1, writes + int(write))
            return None


# ----- the gate (review finding L2) -------------------------------------------------------------------


class PortalGate:
    """What the gate asks before a portal request reaches its route. ``check(method, authorization)``
    returns the caller or raises the ``ApiError`` to answer; ``install_portal`` sets it. Unset, every portal
    address is 404 (fail closed)."""

    def __init__(self) -> None:
        self.check: Callable[[str, str | None], Principal] | None = None


class PortalGateMiddleware:
    """Runs the gate for every request under ``prefix`` before the route reads, parses or validates its body
    (review finding L2): with the portal off, without a valid token, over the limit or with a suspended
    account, the answer is the gate's, never a validation error. A request that passes carries its caller to
    the route, which checks the token again."""

    def __init__(
        self, app: ASGIApp, gate: PortalGate, prefix: str, body_seconds: float = BODY_SECONDS
    ) -> None:
        self._app = app
        self._gate = gate
        self._prefix = prefix
        self._body_seconds = body_seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # the path the router matches, without any root path (post-fix review N6)
        if scope["type"] != "http" or not routed_path(scope).startswith(self._prefix):
            await self._app(scope, receive, send)
            return
        check = self._gate.check
        try:
            if check is None:
                raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, NOT_FOUND_DETAIL)
            who = await anyio.to_thread.run_sync(
                check, str(scope.get("method", "GET")), _authorization(scope)
            )
        except ApiError as exc:
            response = error_response(
                scope,
                exc.status_code,
                exc.code,
                str(exc.detail),
                retry_after=exc.retry_after,
                bearer_challenge=exc.bearer_challenge,
            )
            await response(scope, receive, send)
            return
        scope.setdefault("state", {})[_PRINCIPAL_KEY] = who
        await self._app(scope, receive_within(receive, self._body_seconds), send)


def _authorization(scope: Scope) -> str | None:
    """The one ``Authorization`` header, or ``None``; several are no credential."""
    values = [bytes(v) for k, v in scope.get("headers", []) if bytes(k).lower() == b"authorization"]
    if len(values) != 1:
        return None
    try:
        return values[0].decode("ascii")
    except UnicodeDecodeError:
        return None


# ----- the routes --------------------------------------------------------------------------------------


def portal_error(exc: PortalError) -> ApiError:
    """The one API error each domain refusal becomes."""
    if isinstance(exc, UnauthenticatedError):
        return ApiError(
            status.HTTP_401_UNAUTHORIZED, UNAUTHENTICATED, UNAUTHENTICATED_DETAIL, bearer_challenge=True
        )
    if isinstance(exc, NotFoundError):
        return ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, NOT_FOUND_DETAIL)
    if isinstance(exc, OrganisationSuspendedError):
        return ApiError(status.HTTP_403_FORBIDDEN, ORGANISATION_SUSPENDED, ORGANISATION_SUSPENDED_DETAIL)
    if isinstance(exc, ForbiddenError):
        return ApiError(status.HTTP_403_FORBIDDEN, FORBIDDEN, FORBIDDEN_DETAIL)
    if isinstance(exc, ConflictError):
        detail = CONFLICT_DETAILS.get(exc.kind, "The request cannot be applied now.")
        # the kind (from a fixed list) lets a page word the conflict in its own language
        kind = FieldErrorOut(location="body", message=detail, type=f"conflict_{exc.kind}")
        return ApiError(status.HTTP_409_CONFLICT, CONFLICT, detail, errors=[kind])
    if isinstance(exc, InvalidInputError):
        problem = FieldErrorOut(location=f"body.{exc.field}", message=exc.rule, type="portal_rule")
        return ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            INVALID_REQUEST,
            f"The request is not valid: {exc.rule} ({exc.field}).",
            errors=[problem],
        )
    return ApiError(status.HTTP_403_FORBIDDEN, FORBIDDEN, FORBIDDEN_DETAIL)


def install_portal(
    app: FastAPI,
    *,
    gate: PortalGate,
    service: Callable[[], PortalService | None],
    secret: Callable[[], bytes | None],
    limiter: PortalLimiter,
    max_token_minutes: int,
    unavailable: tuple[type[BaseException], ...],
    qr: Callable[[str], QrCode] = qr_code,
) -> None:
    """Registers the portal routes (always, so that the contract does not depend on configuration) and sets
    the gate's check (``PortalGateMiddleware`` must wrap the routes). ``service`` returns ``None`` when the
    portal is off; ``unavailable`` lists the exceptions that mean the store or the catalogue cannot be used
    (503); ``qr`` encodes a guide's local preview address as a QR code (T6)."""

    def portal() -> PortalService:
        active = service()
        if active is None or secret() is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, NOT_FOUND_DETAIL)
        return active

    def verified(authorization: str | None) -> Principal:
        key = secret()
        if key is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, NOT_FOUND_DETAIL)
        scheme, _, token = (authorization or "").partition(" ")
        if scheme != "Bearer" or not token:
            raise portal_error(UnauthenticatedError("no token"))
        try:
            return verify(key, token.strip(), now=int(time.time()), max_minutes=max_token_minutes)
        except UnauthenticatedError as exc:
            raise portal_error(exc) from exc

    def unavailable_error(exc: BaseException) -> ApiError:
        logger.warning("portal unavailable: %s", type(exc).__name__)
        return ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, PORTAL_UNAVAILABLE, PORTAL_UNAVAILABLE_DETAIL)

    def check(method: str, authorization: str | None) -> Principal:
        """The gate: portal on, token valid, within the limits, account active (in this order)."""
        active = portal()
        who = verified(authorization)
        wait = limiter.admit(who.user_id, write=method in _UNSAFE)
        if wait is not None:
            raise ApiError(
                status.HTTP_429_TOO_MANY_REQUESTS, RATE_LIMITED, RATE_LIMITED_DETAIL, retry_after=wait
            )
        try:
            active.authenticate(who)
        except PortalError as exc:
            raise portal_error(exc) from exc
        except unavailable as exc:
            raise unavailable_error(exc) from exc
        return who

    gate.check = check

    def run[T](
        request: Request, authorization: str | None, call: Callable[[PortalService, Principal], T]
    ) -> T:
        active = portal()
        who = verified(authorization)
        if getattr(request.state, _PRINCIPAL_KEY, None) != who:
            # the gate did not pass this request (or passed another caller): no identity
            raise portal_error(UnauthenticatedError("gate"))
        try:
            return call(active, who)
        except PortalError as exc:
            raise portal_error(exc) from exc
        except unavailable as exc:
            raise unavailable_error(exc) from exc

    common: dict[str, Any] = {"tags": [PORTAL_TAG], "responses": PORTAL_ERROR_RESPONSES}
    org_path = f"{PORTAL_PREFIX}/organisations/{{tenant_id}}"

    @app.get(
        f"{PORTAL_PREFIX}/me", response_model=MeOut, summary="The caller and their organisations", **common
    )
    def me(request: Request, authorization: AuthorizationHeader = None) -> MeOut:
        view: MeView = run(request, authorization, lambda svc, who: svc.me(who))
        return MeOut(
            user_id=view.user.user_id,
            display_name=view.user.display_name,
            is_operator=view.user.is_operator,
            organisations=[
                MyOrganisationOut(
                    tenant_id=item.organisation.tenant_id,
                    display_name=item.organisation.display_name,
                    status=item.organisation.status.value,
                    role=item.role.value,
                )
                for item in view.organisations
            ],
        )

    @app.get(org_path, response_model=OrganisationOut, summary="An organisation's profile", **common)
    def organisation(
        tenant_id: str, request: Request, authorization: AuthorizationHeader = None
    ) -> OrganisationOut:
        return _organisation_out(
            run(request, authorization, lambda svc, who: svc.organisation(who, tenant_id))
        )

    @app.patch(f"{org_path}/profile", response_model=OrganisationOut, summary="Change the profile", **common)
    def update_profile(
        tenant_id: str, body: ProfileIn, request: Request, authorization: AuthorizationHeader = None
    ) -> OrganisationOut:
        changes = body.model_dump(exclude_unset=True, exclude={"expected_version"})
        view = run(
            request,
            authorization,
            lambda svc, who: svc.update_profile(who, tenant_id, changes, body.expected_version),
        )
        return _organisation_out(view)

    @app.get(f"{org_path}/members", response_model=list[MemberOut], summary="The members and roles", **common)
    def members(
        tenant_id: str, request: Request, authorization: AuthorizationHeader = None
    ) -> list[MemberOut]:
        return [
            _member_out(m) for m in run(request, authorization, lambda svc, who: svc.members(who, tenant_id))
        ]

    @app.put(
        f"{org_path}/members/{{user_id}}",
        response_model=MemberOut,
        summary="Change a member's role (only the platform adds members)",
        **common,
    )
    def set_role(
        tenant_id: str,
        user_id: str,
        body: MemberIn,
        request: Request,
        authorization: AuthorizationHeader = None,
    ) -> MemberOut:
        member = run(
            request, authorization, lambda svc, who: svc.set_role(who, tenant_id, user_id, body.role)
        )
        return _member_out(member)

    @app.delete(
        f"{org_path}/members/{{user_id}}",
        status_code=204,
        summary="Remove a member",
        response_class=Response,
        **common,
    )
    def remove_member(
        tenant_id: str, user_id: str, request: Request, authorization: AuthorizationHeader = None
    ) -> Response:
        run(request, authorization, lambda svc, who: svc.remove_member(who, tenant_id, user_id))
        return Response(status_code=204)

    @app.get(
        f"{org_path}/itineraries", response_model=list[ItineraryOut], summary="Curated itineraries", **common
    )
    def itineraries(
        tenant_id: str, request: Request, authorization: AuthorizationHeader = None
    ) -> list[ItineraryOut]:
        found = run(request, authorization, lambda svc, who: svc.itineraries(who, tenant_id))
        return [_itinerary_out(item) for item in found]

    @app.post(
        f"{org_path}/itineraries",
        response_model=ItineraryOut,
        status_code=201,
        summary="Curate an itinerary (draft)",
        **common,
    )
    def create_itinerary(
        tenant_id: str, body: ItineraryIn, request: Request, authorization: AuthorizationHeader = None
    ) -> ItineraryOut:
        created = run(
            request,
            authorization,
            lambda svc, who: svc.create_itinerary(who, tenant_id, body.title, body.note, body.stops),
        )
        return _itinerary_out(created)

    @app.get(
        f"{org_path}/itineraries/{{itinerary_id}}",
        response_model=ItineraryOut,
        summary="One itinerary",
        **common,
    )
    def itinerary(
        tenant_id: str, itinerary_id: str, request: Request, authorization: AuthorizationHeader = None
    ) -> ItineraryOut:
        found = run(request, authorization, lambda svc, who: svc.itinerary(who, tenant_id, itinerary_id))
        return _itinerary_out(found)

    @app.put(
        f"{org_path}/itineraries/{{itinerary_id}}",
        response_model=ItineraryOut,
        summary="Change an itinerary",
        **common,
    )
    def update_itinerary(
        tenant_id: str,
        itinerary_id: str,
        body: ItineraryIn,
        request: Request,
        authorization: AuthorizationHeader = None,
    ) -> ItineraryOut:
        saved = run(
            request,
            authorization,
            lambda svc, who: svc.update_itinerary(
                who, tenant_id, itinerary_id, body.title, body.note, body.stops, body.expected_version
            ),
        )
        return _itinerary_out(saved)

    @app.delete(
        f"{org_path}/itineraries/{{itinerary_id}}",
        status_code=204,
        response_class=Response,
        summary="Delete an itinerary (its links are detached)",
        **common,
    )
    def delete_itinerary(
        tenant_id: str, itinerary_id: str, request: Request, authorization: AuthorizationHeader = None
    ) -> Response:
        run(request, authorization, lambda svc, who: svc.delete_itinerary(who, tenant_id, itinerary_id))
        return Response(status_code=204)

    @app.get(f"{org_path}/links", response_model=list[LinkOut], summary="Branded links (draft)", **common)
    def links(tenant_id: str, request: Request, authorization: AuthorizationHeader = None) -> list[LinkOut]:
        return [
            _link_out(link)
            for link in run(request, authorization, lambda svc, who: svc.links(who, tenant_id))
        ]

    @app.post(
        f"{org_path}/links",
        response_model=LinkOut,
        status_code=201,
        summary="Define a branded link (draft)",
        **common,
    )
    def create_link(
        tenant_id: str, body: LinkIn, request: Request, authorization: AuthorizationHeader = None
    ) -> LinkOut:
        created = run(
            request,
            authorization,
            lambda svc, who: svc.create_link(who, tenant_id, body.slug, body.label, body.itinerary_id),
        )
        return _link_out(created)

    @app.put(
        f"{org_path}/links/{{link_id}}", response_model=LinkOut, summary="Change a branded link", **common
    )
    def update_link(
        tenant_id: str,
        link_id: str,
        body: LinkIn,
        request: Request,
        authorization: AuthorizationHeader = None,
    ) -> LinkOut:
        saved = run(
            request,
            authorization,
            lambda svc, who: svc.update_link(
                who, tenant_id, link_id, body.slug, body.label, body.itinerary_id, body.expected_version
            ),
        )
        return _link_out(saved)

    @app.delete(
        f"{org_path}/links/{{link_id}}",
        status_code=204,
        response_class=Response,
        summary="Delete a branded link",
        **common,
    )
    def delete_link(
        tenant_id: str, link_id: str, request: Request, authorization: AuthorizationHeader = None
    ) -> Response:
        run(request, authorization, lambda svc, who: svc.delete_link(who, tenant_id, link_id))
        return Response(status_code=204)

    @app.get(
        f"{org_path}/guides",
        response_model=list[GuideOut],
        summary="Guest guides: each branded link's state for the local preview (T6)",
        **common,
    )
    def guides(tenant_id: str, request: Request, authorization: AuthorizationHeader = None) -> list[GuideOut]:
        def call(svc: PortalService, who: Principal) -> list[GuideOut]:
            return [_guide_out(item, svc.guest_address(item)) for item in svc.guides(who, tenant_id)]

        return run(request, authorization, call)

    @app.put(
        f"{org_path}/links/{{link_id}}/guide",
        response_model=GuideOut,
        summary="Administrator: approve a link's guest guide for the local preview, or withdraw it (T6)",
        **common,
    )
    def set_guide(
        tenant_id: str,
        link_id: str,
        body: GuideIn,
        request: Request,
        authorization: AuthorizationHeader = None,
    ) -> GuideOut:
        def call(svc: PortalService, who: Principal) -> GuideOut:
            guide = svc.set_guide(
                who, tenant_id, link_id, body.status, body.link_version, body.itinerary_version
            )
            return _guide_out(guide, svc.guest_address(guide))

        return run(request, authorization, call)

    @app.get(
        f"{org_path}/links/{{link_id}}/qr",
        response_model=QrOut,
        summary="The QR code of a guide in the local preview (T6)",
        **common,
    )
    def guide_qr(
        tenant_id: str, link_id: str, request: Request, authorization: AuthorizationHeader = None
    ) -> QrOut:
        address = run(request, authorization, lambda svc, who: svc.guide_address(who, tenant_id, link_id))
        code = qr(address)
        return QrOut(
            link_id=link_id,
            url=code.text,
            version=code.version,
            error_correction=code.error_level,
            size=code.size,
            modules=list(code.modules),
        )

    @app.get(
        f"{org_path}/analytics",
        response_model=FiguresOut,
        summary="The organisation's own guest figures, aggregated, none below 10 (T6)",
        **common,
    )
    def analytics(
        tenant_id: str,
        request: Request,
        authorization: AuthorizationHeader = None,
        first_day: Annotated[
            str | None, Query(alias="from", max_length=10, description="The first day, YYYY-MM-DD.")
        ] = None,
        last_day: Annotated[
            str | None, Query(alias="to", max_length=10, description="The last day, YYYY-MM-DD.")
        ] = None,
    ) -> FiguresOut:
        found = run(request, authorization, lambda svc, who: svc.figures(who, tenant_id, first_day, last_day))
        return _figures_out(found)

    @app.get(
        f"{org_path}/audit", response_model=list[AuditOut], summary="The audit log (latest first)", **common
    )
    def audit(
        tenant_id: str,
        request: Request,
        authorization: AuthorizationHeader = None,
        before: Annotated[
            int | None,
            Query(ge=1, le=MAX_COUNTER, description="Only records numbered below this one (the next page)."),
        ] = None,
    ) -> list[AuditOut]:
        found = run(request, authorization, lambda svc, who: svc.audit(who, tenant_id, before=before))
        return [_audit_out(r) for r in found]

    @app.get(
        f"{PORTAL_PREFIX}/operator/organisations",
        response_model=list[OperatorOrganisationOut],
        summary="Platform operator: organisation names and statuses",
        **common,
    )
    def operator_organisations(
        request: Request, authorization: AuthorizationHeader = None
    ) -> list[OperatorOrganisationOut]:
        found = run(request, authorization, lambda svc, who: svc.operator_organisations(who))
        return [_operator_out(org) for org in found]

    @app.post(
        f"{PORTAL_PREFIX}/operator/organisations",
        response_model=OperatorOrganisationOut,
        status_code=201,
        summary="Platform operator: create an organisation with its first administrator",
        **common,
    )
    def operator_create(
        body: OperatorOrganisationIn, request: Request, authorization: AuthorizationHeader = None
    ) -> OperatorOrganisationOut:
        created = run(
            request,
            authorization,
            lambda svc, who: svc.operator_create_organisation(who, body.display_name, body.admin_user_id),
        )
        return _operator_out(created)

    @app.put(
        f"{PORTAL_PREFIX}/operator/organisations/{{tenant_id}}/members/{{user_id}}",
        response_model=EnrolledOut,
        status_code=201,
        summary="Platform operator: add an existing development user to an organisation",
        **common,
    )
    def operator_enrol(
        tenant_id: str,
        user_id: str,
        body: MemberIn,
        request: Request,
        authorization: AuthorizationHeader = None,
    ) -> EnrolledOut:
        member = run(
            request, authorization, lambda svc, who: svc.operator_enrol(who, tenant_id, user_id, body.role)
        )
        return EnrolledOut(
            tenant_id=member.tenant_id,
            user_id=member.user_id,
            role=member.role.value,
            created_at=member.created_at,
        )

    @app.put(
        f"{PORTAL_PREFIX}/operator/organisations/{{tenant_id}}/status",
        status_code=204,
        response_class=Response,
        summary="Platform operator: suspend or reactivate an organisation",
        **common,
    )
    def operator_status(
        tenant_id: str, body: StatusIn, request: Request, authorization: AuthorizationHeader = None
    ) -> Response:
        run(request, authorization, lambda svc, who: svc.operator_set_status(who, tenant_id, body.status))
        return Response(status_code=204)
