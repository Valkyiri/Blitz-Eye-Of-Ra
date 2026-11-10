"""The demonstration page: one HTML document, one stylesheet and one script, served by the API application.

The page calls the v1 endpoints of the same origin and nothing else. Assets are served by name from a fixed
list, so no request path ever reaches the file system, and neither route is part of the OpenAPI contract.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from fastapi import FastAPI, Response, status

from eye_of_ra.interfaces.api_errors import NOT_FOUND, ApiError

STATIC_DIR: Final = Path(__file__).resolve().parent / "static"
INDEX_FILE: Final = "index.html"
ASSETS: Final = {
    "app.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
}
_REVALIDATE: Final = {"Cache-Control": "no-cache"}


class UiAssetsMissingError(RuntimeError):
    """The package was installed without the files of the demonstration page."""


def install_ui(app: FastAPI) -> None:
    missing = [name for name in (INDEX_FILE, *ASSETS) if not (STATIC_DIR / name).is_file()]
    if missing:
        raise UiAssetsMissingError(f"demonstration page files missing from the package: {', '.join(missing)}")

    @app.get("/", include_in_schema=False)
    def index() -> Response:
        return Response(
            (STATIC_DIR / INDEX_FILE).read_bytes(), media_type="text/html; charset=utf-8", headers=_REVALIDATE
        )

    @app.get("/static/{name}", include_in_schema=False)
    def asset(name: str) -> Response:
        media_type = ASSETS.get(name)
        if media_type is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, "No such asset.")
        return Response((STATIC_DIR / name).read_bytes(), media_type=media_type, headers=_REVALIDATE)
