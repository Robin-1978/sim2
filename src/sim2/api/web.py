from __future__ import annotations

import re
from pathlib import Path


_WEB_ROOT = Path(__file__).resolve().parents[1] / "web"
_PORTRAIT_ROOT = _WEB_ROOT.parent / "assets" / "portraits"
_ASSET_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}


def web_asset(path: str) -> tuple[bytes, str] | None:
    """Return one bundled browser asset, rejecting path traversal.

    The game and admin clients load native ES modules from ``web/js``; the
    resolver therefore accepts nested files under the web root while still
    refusing absolute paths, parent traversal and unknown extensions.
    """

    if path in {"/v2", "/v2/"}:
        path = "/v2/index.html"
    name = "index.html" if path in {"", "/", "/index.html"} else path.removeprefix("/")
    if not name or name.startswith("/"):
        return None
    # Keep the stable public URLs for saved and cached clients.
    if re.fullmatch(r"portrait-[0-9]{2}\.webp", name):
        portrait = _PORTRAIT_ROOT / name
        return (portrait.read_bytes(), "image/webp") if portrait.is_file() else None
    candidate = (_WEB_ROOT / name).resolve()
    try:
        candidate.relative_to(_WEB_ROOT)
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    content_type = _ASSET_TYPES.get(candidate.suffix.lower())
    if content_type is None:
        return None
    return candidate.read_bytes(), content_type
