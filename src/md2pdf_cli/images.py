"""Embed local images in the HTML so the PDF page can show them.

The page is built with `set_content`, so it has no base URL: a relative
`<img src="diagram.svg">` resolves against nothing and prints as a broken image.
Local files are read and inlined as data URIs, resolved against the Markdown
file's folder. Remote (`http`, `https`) and `data:` sources are left alone.
"""

from __future__ import annotations

import base64
import logging
import mimetypes
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

logger = logging.getLogger("md2pdf")

# markdown-it writes src="..."; raw HTML in the Markdown may use either quote.
_IMG_SRC = re.compile(r"""(<img\b[^>]*?\bsrc\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE | re.DOTALL)

_MIME_TYPES = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".bmp": "image/bmp",
}


def inline_local_images(html: str, base_dir: Path) -> str:
    """Replace each local image source with a data URI of the file it names."""

    def _replace(match: re.Match[str]) -> str:
        prefix, quote, src = match.groups()
        path = _local_path(src, base_dir)
        if path is None:
            return match.group(0)
        if not path.is_file():
            logger.warning("Image not found, left as is: %s", path)
            return match.group(0)
        mime = _MIME_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
        if mime is None or not mime.startswith("image/"):
            logger.warning("Not an image type, left as is: %s", path)
            return match.group(0)
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"{prefix}{quote}data:{mime};base64,{data}{quote}"

    return _IMG_SRC.sub(_replace, html)


def _local_path(src: str, base_dir: Path) -> Path | None:
    """The file a source points at, or None when it is not a local file."""
    src = src.strip().replace("&amp;", "&")
    if not src or src.startswith("#"):
        return None
    parts = urlsplit(src)
    if parts.scheme == "file":
        return Path(unquote(parts.path))
    # A one-letter scheme is a Windows drive (C:\...), not a URL scheme.
    if parts.scheme and len(parts.scheme) > 1:
        return None  # http, https, data, and anything else the browser resolves itself
    # markdown-it percent-encodes the path (Korean names, spaces); a query or
    # fragment is not part of a file name.
    path = Path(unquote(parts.path if not parts.scheme else src))
    return path if path.is_absolute() else (base_dir / path).resolve()
