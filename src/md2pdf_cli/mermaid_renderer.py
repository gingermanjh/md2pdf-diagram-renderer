"""Render Mermaid blocks inside the Playwright Chromium that already prints the PDF.

The browser build of Mermaid is fetched at run time, always the latest release,
so there is no Node.js, mermaid-cli or second (puppeteer) Chrome to keep in step.
The last copy that loaded in the browser is kept as a fallback for runs without
network access, or for a fetched file that turns out not to be Mermaid.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import http.client
import logging
import os
from pathlib import Path
import re
import tempfile
import urllib.request

from ._paths import data_dir
from .errors import DependencyError, DiagramRenderError
from .parser import DiagramBlock

logger = logging.getLogger("md2pdf")

# Two independent CDNs serving the same npm file, tried in order.
MERMAID_JS_URLS = (
    "https://cdn.jsdelivr.net/npm/mermaid@latest/dist/mermaid.min.js",
    "https://unpkg.com/mermaid@latest/dist/mermaid.min.js",
)
# Per CDN. Short, so a network that swallows requests falls back to the cache soon.
FETCH_TIMEOUT_SECONDS = 15

_BLANK_PAGE = "<!DOCTYPE html><html><body></body></html>"
_INITIALIZE = "mermaid.initialize({ startOnLoad: false })"
_RENDER = "async ([id, code]) => (await mermaid.render(id, code)).svg"
_COMMAND = "mermaid.render (Playwright Chromium)"


@dataclass(frozen=True)
class MermaidScripts:
    """The build fetched just now and the last copy that loaded; either may be missing."""

    latest: str | None
    cached: str | None


def mermaid_js_cache_path() -> Path:
    return data_dir() / "mermaid.min.js"


def load_mermaid_js() -> MermaidScripts:
    """Fetch the latest Mermaid browser build and read the cached copy beside it.

    Whether a script is really Mermaid is only known once it loads in the browser,
    so nothing is cached here: `render_mermaid_svgs` caches the one that loads.
    """
    latest, failures = _fetch_latest()
    cache = mermaid_js_cache_path()
    cached = cache.read_text(encoding="utf-8") if cache.exists() else None
    if latest is None and cached is None:
        raise DependencyError(
            ["Could not fetch Mermaid and no cached copy exists:", *failures]
        )
    if latest is None:
        logger.warning(
            "Could not fetch the latest Mermaid; using the copy cached at %s", cache
        )
    return MermaidScripts(latest=latest, cached=cached)


def _fetch_latest() -> tuple[str | None, list[str]]:
    failures: list[str] = []
    for url in MERMAID_JS_URLS:
        try:
            # urlopen honours HTTPS_PROXY and the OS's explicitly set proxy, not a PAC file.
            with urllib.request.urlopen(url, timeout=FETCH_TIMEOUT_SECONDS) as response:
                return response.read().decode("utf-8"), failures
        except (OSError, http.client.HTTPException, UnicodeDecodeError) as exc:
            # HTTPException covers a connection cut mid-body (IncompleteRead).
            failures.append(f"{url}: {exc!r}")
    return None, failures


def _write_cache(script: str) -> None:
    cache = mermaid_js_cache_path()
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        # A uniquely named partial file, so two runs at once never interleave writes.
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=cache.parent, suffix=".partial", delete=False
        ) as partial:
            partial.write(script)
        os.replace(partial.name, cache)
    except OSError as exc:  # a read-only home still renders, it just has no fallback
        logger.warning("Could not cache Mermaid at %s: %s", cache, exc)


def render_mermaid_svgs(
    blocks: list[DiagramBlock], *, scripts: MermaidScripts, timeout: int
) -> dict[int, str]:
    """Render every Mermaid block in one browser page and return SVG by block index.

    Runs on Playwright's async API: `asyncio.wait_for` gives up on a render that
    never returns, even one stuck in a synchronous loop, and closing the browser
    then ends it.
    """
    return asyncio.run(_render_all(blocks, scripts=scripts, timeout=timeout))


async def _render_all(
    blocks: list[DiagramBlock], *, scripts: MermaidScripts, timeout: int
) -> dict[int, str]:
    from playwright.async_api import Error as PlaywrightError
    from playwright.async_api import async_playwright

    svgs: dict[int, str] = {}
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await _page_with_mermaid(browser, scripts, timeout)
            for block in blocks:
                try:
                    svg = await asyncio.wait_for(
                        page.evaluate(_RENDER, [f"mermaid-{block.index}", block.code]),
                        timeout,
                    )
                except asyncio.TimeoutError as exc:
                    raise _render_error(block, f"Timed out after {timeout} seconds") from exc
                except PlaywrightError as exc:
                    raise _render_error(block, _page_error(str(exc))) from exc
                if "<svg" not in svg or "</svg>" not in svg:
                    raise _render_error(block, "Mermaid output is not a valid SVG payload.")
                svgs[block.index] = svg
        finally:
            await browser.close()
    return svgs


async def _page_with_mermaid(browser, scripts: MermaidScripts, timeout: int):  # noqa: ANN001
    """A page where `mermaid` is defined: the latest build if it loads, else the cache.
    The script that loads is the one cached; one that does not never replaces it."""
    from playwright.async_api import Error as PlaywrightError

    candidates = [(scripts.latest, True)]
    if scripts.cached is not None and scripts.cached != scripts.latest:
        candidates.append((scripts.cached, False))

    errors: list[str] = []
    for script, fetched in candidates:
        if script is None:
            continue
        page = await browser.new_page()
        try:
            await asyncio.wait_for(_load(page, script), timeout)
        except (PlaywrightError, asyncio.TimeoutError) as exc:
            errors.append(_page_error(str(exc)) or "timed out")
            await page.close()
            continue
        if fetched:
            _write_cache(script)
        elif scripts.latest is not None:
            logger.warning(
                "The latest Mermaid did not load (%s); using the cached copy", errors[-1]
            )
        return page

    raise DependencyError(["Mermaid did not load in the browser:", *errors])


async def _load(page, script: str) -> None:  # noqa: ANN001
    await page.set_content(_BLANK_PAGE)
    await page.add_script_tag(content=script)
    await page.evaluate(_INITIALIZE)


def _render_error(block: DiagramBlock, message: str) -> DiagramRenderError:
    return DiagramRenderError(
        kind="mermaid",
        index=block.index,
        source_line=block.source_line,
        command=_COMMAND,
        stderr=message,
    )


_STACK_FRAME = re.compile(r"^\s+at \S")


def _page_error(message: str) -> str:
    """Keep Mermaid's own message (it points at the line and column) and drop the
    JavaScript stack and Playwright's call log that follow it."""
    head = message.split("\nCall log:", 1)[0]
    lines = [line for line in head.splitlines() if not _STACK_FRAME.match(line)]
    return "\n".join(lines).removeprefix("Page.evaluate: ").strip()
