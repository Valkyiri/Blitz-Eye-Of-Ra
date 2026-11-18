"""Guest guides' public routes, ``/v1/guest/...`` (tourism product T6, contract 1.5.0; D-045 Proposed; D-Q45
OPEN).

Development only, on this machine: the routes answer only while the partner portal is on
(``EYE_OF_RA_PORTAL_IDENTITY=fake``) and, under ``serve``, only on a loopback address. Off, every guest
address is 404 ``not_found`` like an unknown one. No account, token or cookie: a guest needs nothing but
the guide's code, which grants nothing but the guide's public view.

- ``GET /v1/guest/guides/{code}``: the guide, if an administrator approved it and nothing changed since. An
  unknown or malformed code is 404 ``not_found``; a known guide that is withdrawn, changed since its approval
  or of a suspended organisation is 410 ``guide_unavailable`` (which of these is not said). Reading a guide
  counts nothing.
- ``POST /v1/guest/guides/{code}/events``: one opening of the guide, or one opened place of it, sent by the
  guide page only after the guest agreed to counting. 204 whether or not it was counted: a repeated key is
  counted once, and valid events of guides guests may open are counted up to a limit per guide and minute
  and one for all guides of the same organisation (never shared between organisations: T6 final review F2);
  beyond it they are not counted, and the answer is the same 204, so that it tells no sender how many events
  arrived (T6 post-fix finding 1). Refused events count against no limit.

Bodies are at most 1 KiB and must arrive within 10 seconds. A change sent from another site is refused by the
host guard of ``serve`` (403 ``cross_site_request``), as for every change.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any, Final

from fastapi import FastAPI, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from eye_of_ra.application.guest import GuestService
from eye_of_ra.domain.guest_guides import SUPPRESS_BELOW, GuestEvent, GuideUnavailableError
from eye_of_ra.domain.tenancy import InvalidInputError, NotFoundError, PortalError
from eye_of_ra.interfaces.admission import receive_within
from eye_of_ra.interfaces.api_errors import (
    GUIDE_UNAVAILABLE,
    GUIDE_UNAVAILABLE_DETAIL,
    INVALID_REQUEST,
    NOT_FOUND,
    PORTAL_UNAVAILABLE,
    PORTAL_UNAVAILABLE_DETAIL,
    ApiError,
    ErrorResponse,
    FieldErrorOut,
    routed_path,
)

logger = logging.getLogger("eye_of_ra.guest")

GUEST_PREFIX: Final = "/v1/guest"
GUEST_TAG: Final = "guest"
MAX_BODY_BYTES: Final = 1024
BODY_SECONDS: Final = 10.0
NOT_FOUND_DETAIL: Final = "There is nothing at this address."


def _documented(description: str) -> dict[str, Any]:
    return {"model": ErrorResponse, "description": description}


GUEST_ERROR_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status.HTTP_403_FORBIDDEN: _documented("An event sent from another site (`cross_site_request`)."),
    status.HTTP_404_NOT_FOUND: _documented(
        "No guide with this code, a malformed code, or guides are off on this server (`not_found`)."
    ),
    status.HTTP_410_GONE: _documented(
        "The guide exists but is not shown now: withdrawn, changed since its approval, or its organisation "
        "suspended (`guide_unavailable`; which one is not said)."
    ),
    status.HTTP_413_CONTENT_TOO_LARGE: _documented("The body is larger than 1 KiB (`request_too_large`)."),
    status.HTTP_422_UNPROCESSABLE_CONTENT: _documented("A field breaks a rule (`invalid_request`)."),
    status.HTTP_503_SERVICE_UNAVAILABLE: _documented(
        "The guides' store, or the catalogue of places, is unavailable (`portal_unavailable`, "
        "`pipeline_unavailable`)."
    ),
}

_CLOSED = ConfigDict(extra="forbid", str_strip_whitespace=False)


class CountingOut(BaseModel):
    """What counting would keep, for the guest's page to say before it asks."""

    consent: str = Field(default="required", description="Always `required`: nothing is sent before it.")
    events: list[str] = Field(
        default=[event.value for event in GuestEvent],
        description="`opened` (once per opening of the page) and `landmark_viewed` (once per place opened).",
    )
    kept_days: int = Field(description="Figures are deleted after this many days (D-Q45: provisional).")
    shown_from: int = Field(
        default=SUPPRESS_BELOW,
        description="Reports never show the organisation a figure below this; someone who also sends events "
        "to the guide can still work out a smaller one (D-Q45).",
    )
    stored: list[str] = Field(
        default=["day", "event", "place", "origin", "count"],
        description="All that is kept: a number per day, event, place and origin. No photograph, question, "
        "location, address, device identifier, cookie or time of day.",
    )


class GuestGuideOut(BaseModel):
    """A guide as a guest sees it. Everything but the places is the organisation's own text."""

    partner_name: str = Field(description="The organisation's name.")
    label: str = Field(description="The branded link's label, written by the organisation.")
    title: str = Field(description="The itinerary's title, written by the organisation.")
    note: str = Field(description="Written by the organisation: never a cited source or a historical fact.")
    content_kind: str = Field(
        default="business_written", description="Always `business_written`: none of it is a cited source."
    )
    stops: list[str] = Field(description="Landmark ids in the organisation's order; the page names them.")
    status: str = Field(
        default="preview", description="Always `preview`: a development preview, not published."
    )
    development_preview: bool = Field(default=True, description="Always true.")
    counting: CountingOut


class GuestEventIn(BaseModel):
    model_config = _CLOSED
    event: str = Field(max_length=32, description="`opened` or `landmark_viewed`.")
    landmark_id: str | None = Field(
        default=None, max_length=90, description="The place opened; one of the guide's. `null` for `opened`."
    )
    key: str = Field(
        max_length=32, description="22 base64url characters made for this event only: counted once."
    )
    consent: str = Field(
        max_length=16, description="Always `granted`: the guest agreed to counting before the page sent it."
    )


class GuestLimiter:
    """Counted events per guide and per organisation (all its guides together), in fixed one-minute windows,
    in this process's memory. Every window starts empty, so memory is bounded by one minute's events; beyond
    a guide's limit, or its organisation's, events are not counted until the next window (and nothing tells
    the sender so). No per-minute limit is shared between organisations: one organisation's events never use
    up another's limit (T6 final review F2). The replay keys of ``application/guest.py`` are still one store
    for every organisation (post-fix review C-1, narrow check D-F5; a residual for D-Q45)."""

    def __init__(
        self, per_guide: int, per_organisation: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._per_guide = per_guide
        self._per_organisation = per_organisation
        self._clock = clock
        self._lock = threading.Lock()
        self._window = -1
        self._guides: dict[str, int] = {}
        self._organisations: dict[str, int] = {}

    def admit(self, guide: str, organisation: str) -> int | None:
        """``None`` when admitted; else the seconds until the next window. ``organisation`` is the opaque key
        of the guide's organisation (``GuestGuide.limit_key``)."""
        now = self._clock()
        window = int(now // 60)
        with self._lock:
            if window != self._window:
                self._window, self._guides, self._organisations = window, {}, {}
            if (
                self._organisations.get(organisation, 0) >= self._per_organisation
                or self._guides.get(guide, 0) >= self._per_guide
            ):
                return max(1, int(60 - now % 60))
            self._organisations[organisation] = self._organisations.get(organisation, 0) + 1
            self._guides[guide] = self._guides.get(guide, 0) + 1
            return None


class GuestBodyDeadlineMiddleware:
    """A guest request's body must arrive within ``seconds``, so that slow bodies cannot hold connections."""

    def __init__(self, app: ASGIApp, prefix: str, seconds: float = BODY_SECONDS) -> None:
        self._app = app
        self._prefix = prefix
        self._seconds = seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and routed_path(scope).startswith(self._prefix):
            receive = receive_within(receive, self._seconds)
        await self._app(scope, receive, send)


def guest_error(exc: PortalError) -> ApiError:
    """The one API error each refusal becomes; never one that tells a guide's organisation or state."""
    if isinstance(exc, GuideUnavailableError):
        return ApiError(status.HTTP_410_GONE, GUIDE_UNAVAILABLE, GUIDE_UNAVAILABLE_DETAIL)
    if isinstance(exc, InvalidInputError):
        problem = FieldErrorOut(location=f"body.{exc.field}", message=exc.rule, type="guest_rule")
        return ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            INVALID_REQUEST,
            f"The request is not valid: {exc.rule} ({exc.field}).",
            errors=[problem],
        )
    return ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, NOT_FOUND_DETAIL)


def install_guest(
    app: FastAPI,
    *,
    service: Callable[[], GuestService | None],
    limiter: GuestLimiter,
    kept_days: int,
    unavailable: tuple[type[BaseException], ...],
) -> None:
    """Registers the guest routes (always, so that the contract does not depend on configuration).
    ``service`` returns ``None`` when the portal is off (404) and raises the 503 ``ApiError`` when its store
    is broken; ``unavailable`` lists the exceptions that mean the store cannot be used (503)."""

    def run[T](call: Callable[[GuestService], T]) -> T:
        active = service()
        if active is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, NOT_FOUND_DETAIL)
        try:
            return call(active)
        except (NotFoundError, GuideUnavailableError, InvalidInputError) as exc:
            raise guest_error(exc) from exc
        except PortalError as exc:
            raise guest_error(NotFoundError("guide")) from exc
        except unavailable as exc:
            logger.warning("guest guides unavailable: %s", type(exc).__name__)
            raise ApiError(
                status.HTTP_503_SERVICE_UNAVAILABLE, PORTAL_UNAVAILABLE, PORTAL_UNAVAILABLE_DETAIL
            ) from exc

    common: dict[str, Any] = {"tags": [GUEST_TAG], "responses": GUEST_ERROR_RESPONSES}

    @app.get(
        f"{GUEST_PREFIX}/guides/{{code}}",
        response_model=GuestGuideOut,
        summary="A guest guide on the local preview (no account; counts nothing)",
        **common,
    )
    def guest_guide(code: str) -> GuestGuideOut:
        found = run(lambda svc: svc.guide(code))
        return GuestGuideOut(
            partner_name=found.partner_name,
            label=found.label,
            title=found.title,
            note=found.note,
            stops=list(found.stops),
            counting=CountingOut(kept_days=kept_days),
        )

    @app.post(
        f"{GUEST_PREFIX}/guides/{{code}}/events",
        status_code=204,
        response_class=Response,
        summary="Count one opening or one opened place of a guide, with the guest's agreement",
        **common,
    )
    def guest_event(code: str, body: GuestEventIn, request: Request) -> Response:
        del request  # the event says nothing about who sent it, and nothing about the request is kept

        def admit(organisation: str) -> bool:
            return limiter.admit(code, organisation) is None

        run(lambda svc: svc.count(code, body.event, body.landmark_id, body.key, body.consent, admit))
        return Response(status_code=204)
