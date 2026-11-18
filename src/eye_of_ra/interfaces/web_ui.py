"""The demonstration page: one HTML document, one stylesheet and one script, served by the API application,
and the translation catalogs the script reads (tourism product T1: ``static/locales``). The partner portal
(tourism product T5) is a separate page, ``/portal``, with its own script, stylesheet additions and catalogs
(``static/locales/portal``): the tourist page loads none of them. The guest guide (tourism product T6) is a
third page, ``/guide``, with its own script, stylesheet additions and catalogs (``static/locales/guide``); its
API answers only while the portal is on.

The page calls the v1 endpoints of the same origin and nothing else. Assets are served by name from a fixed
list, so no request path ever reaches the file system, and none of these routes is part of the OpenAPI
contract.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from fastapi import FastAPI, Response, status

from eye_of_ra.interfaces.api_errors import NOT_FOUND, ApiError

STATIC_DIR: Final = Path(__file__).resolve().parent / "static"
LOCALES_DIR: Final = STATIC_DIR / "locales"
INDEX_FILE: Final = "index.html"
PORTAL_FILE: Final = "portal.html"
GUIDE_FILE: Final = "guide.html"
ASSETS: Final = {
    "app.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "portal.css": "text/css; charset=utf-8",
    "portal.js": "text/javascript; charset=utf-8",
    "guide.css": "text/css; charset=utf-8",
    "guide.js": "text/javascript; charset=utf-8",
}
PORTAL_LOCALES_DIR: Final = LOCALES_DIR / "portal"
PORTAL_LOCALE_FILES: Final = ("en.json", "fr.json", "es.json", "ar.json")
"""The partner portal's catalogs (T5)."""
GUIDE_LOCALES_DIR: Final = LOCALES_DIR / "guide"
GUIDE_LOCALE_FILES: Final = ("en.json", "fr.json", "es.json", "ar.json")
"""The guest guide's catalogs (T6)."""
LOCALE_FILES: Final = ("en.json", "fr.json", "es.json", "ar.json", "landmarks.json")
"""The translation catalogs of the four languages and the localized landmark names."""
_JSON: Final = "application/json; charset=utf-8"
_REVALIDATE: Final = {"Cache-Control": "no-cache"}


class UiAssetsMissingError(RuntimeError):
    """The package was installed without the files of the demonstration page."""


def install_ui(app: FastAPI) -> None:
    missing = [
        name for name in (INDEX_FILE, PORTAL_FILE, GUIDE_FILE, *ASSETS) if not (STATIC_DIR / name).is_file()
    ]
    missing += [f"locales/{name}" for name in LOCALE_FILES if not (LOCALES_DIR / name).is_file()]
    missing += [
        f"locales/portal/{name}" for name in PORTAL_LOCALE_FILES if not (PORTAL_LOCALES_DIR / name).is_file()
    ]
    missing += [
        f"locales/guide/{name}" for name in GUIDE_LOCALE_FILES if not (GUIDE_LOCALES_DIR / name).is_file()
    ]
    if missing:
        raise UiAssetsMissingError(f"demonstration page files missing from the package: {', '.join(missing)}")

    @app.get("/", include_in_schema=False)
    def index() -> Response:
        return Response(
            (STATIC_DIR / INDEX_FILE).read_bytes(), media_type="text/html; charset=utf-8", headers=_REVALIDATE
        )

    @app.get("/portal", include_in_schema=False)
    def portal() -> Response:
        """The partner portal (development only; its API answers 404 while the portal is off)."""
        return Response(
            (STATIC_DIR / PORTAL_FILE).read_bytes(),
            media_type="text/html; charset=utf-8",
            headers=_REVALIDATE,
        )

    @app.get("/guide", include_in_schema=False)
    def guide() -> Response:
        """A guest guide on the local preview (T6): the page reads the guide's code from its address."""
        return Response(
            (STATIC_DIR / GUIDE_FILE).read_bytes(),
            media_type="text/html; charset=utf-8",
            headers=_REVALIDATE,
        )

    @app.get("/static/locales/guide/{name}", include_in_schema=False)
    def guide_locale_file(name: str) -> Response:
        if name not in GUIDE_LOCALE_FILES:
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, "No such asset.")
        return Response((GUIDE_LOCALES_DIR / name).read_bytes(), media_type=_JSON, headers=_REVALIDATE)

    @app.get("/static/locales/portal/{name}", include_in_schema=False)
    def portal_locale_file(name: str) -> Response:
        if name not in PORTAL_LOCALE_FILES:
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, "No such asset.")
        return Response((PORTAL_LOCALES_DIR / name).read_bytes(), media_type=_JSON, headers=_REVALIDATE)

    @app.get("/static/{name}", include_in_schema=False)
    def asset(name: str) -> Response:
        media_type = ASSETS.get(name)
        if media_type is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, "No such asset.")
        return Response((STATIC_DIR / name).read_bytes(), media_type=media_type, headers=_REVALIDATE)

    @app.get("/static/locales/{name}", include_in_schema=False)
    def locale_file(name: str) -> Response:
        if name not in LOCALE_FILES:
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, "No such asset.")
        return Response((LOCALES_DIR / name).read_bytes(), media_type=_JSON, headers=_REVALIDATE)
