"""QR codes of guest guides (tourism product T6, D-045).

``segno`` (BSD-3-Clause, pure Python, no dependency of its own on Python 3.12; pinned with its hashes in
``uv.lock``) encodes the text; nothing is sent anywhere and no image file is written. The code is made the
same way every time: byte mode, error correction level M (about 15 % of the symbol can be damaged), the
smallest version that holds the text, the mask segno's penalty rules choose, no Micro QR. The result is the
module matrix only (a dark module is ``1``); the partner page draws it and offers it as an SVG file. The tests
read every code back with a decoder of their own (``tests/qr_reader.py``), not with segno.
"""

from __future__ import annotations

from typing import Final

import segno

from eye_of_ra.domain.guest_guides import QrCode

ERROR_LEVEL: Final = "M"
MAX_TEXT: Final = 200
"""A guide's address is about 60 characters; anything longer is refused rather than encoded."""


def qr_code(text: str) -> QrCode:
    """The QR code of ``text``: printable ASCII, at most ``MAX_TEXT`` characters (else ``ValueError``)."""
    if not text or len(text) > MAX_TEXT or not text.isascii() or not text.isprintable():
        raise ValueError("a QR code holds a printable ASCII address of at most 200 characters")
    code = segno.make_qr(text, error=ERROR_LEVEL.lower(), mode="byte", boost_error=False)
    rows = tuple("".join("1" if module else "0" for module in row) for row in code.matrix)
    if code.error != ERROR_LEVEL or not isinstance(code.version, int) or len(rows) != 17 + 4 * code.version:
        raise ValueError("the QR code is not of the expected kind")
    return QrCode(text=text, version=code.version, error_level=ERROR_LEVEL, modules=rows)
