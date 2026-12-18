from __future__ import annotations

import asyncio
import http.client
import io
import logging
import sys
import types

import pytest

from md2pdf_cli import mermaid_renderer
from md2pdf_cli.errors import DependencyError, DiagramRenderError
from md2pdf_cli.mermaid_renderer import (
    MERMAID_JS_URLS,
    MermaidScripts,
    load_mermaid_js,
    mermaid_js_cache_path,
    render_mermaid_svgs,
)
from md2pdf_cli.parser import DiagramBlock

BUNDLE = "/* mermaid 13 */"
OLD_BUNDLE = "/* mermaid 12 */"
# A proxy's block page: answers 200 and even names the URL it refused.
BLOCK_PAGE = "<html>Access to cdn.jsdelivr.net/npm/mermaid@latest is blocked</html>"


@pytest.fixture(autouse=True)
def _isolated_data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))


@pytest.fixture
def md2pdf_log(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture):
    # configure_logging() in other tests stops "md2pdf" from reaching caplog's root handler.
    monkeypatch.setattr(logging.getLogger("md2pdf"), "propagate", True)
    caplog.set_level(logging.WARNING, logger="md2pdf")
    return caplog


def _cache(script: str) -> None:
    mermaid_js_cache_path().parent.mkdir(parents=True, exist_ok=True)
    mermaid_js_cache_path().write_text(script, encoding="utf-8")


def _serve(monkeypatch: pytest.MonkeyPatch, responses: dict[str, object]) -> list[str]:
    """Stand in for the network: each URL maps to a body or to an exception."""
    asked: list[str] = []

    def _urlopen(url: str, timeout: int):  # noqa: ARG001
        asked.append(url)
        outcome = responses.get(url, OSError("unreachable"))
        if isinstance(outcome, Exception):
            raise outcome
        return io.BytesIO(outcome.encode("utf-8"))

    monkeypatch.setattr(mermaid_renderer.urllib.request, "urlopen", _urlopen)
    return asked


# --- Fetching Mermaid ---


def test_the_latest_bundle_is_fetched_but_not_cached_until_it_loads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, {MERMAID_JS_URLS[0]: BUNDLE})

    assert load_mermaid_js() == MermaidScripts(latest=BUNDLE, cached=None)
    assert not mermaid_js_cache_path().exists()


def test_second_cdn_is_used_when_the_first_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = _serve(monkeypatch, {MERMAID_JS_URLS[1]: BUNDLE})

    assert load_mermaid_js().latest == BUNDLE
    assert asked == list(MERMAID_JS_URLS)


def test_a_connection_cut_mid_body_moves_on_like_an_unreachable_cdn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """IncompleteRead is an HTTPException, not an OSError: it skipped the second
    CDN and the cache and ended the run as an unexpected error."""
    _serve(
        monkeypatch,
        {MERMAID_JS_URLS[0]: http.client.IncompleteRead(b"part"), MERMAID_JS_URLS[1]: BUNDLE},
    )

    assert load_mermaid_js().latest == BUNDLE


def test_cached_copy_is_used_when_no_cdn_answers(
    monkeypatch: pytest.MonkeyPatch, md2pdf_log
) -> None:
    _cache(OLD_BUNDLE)
    _serve(monkeypatch, {})

    assert load_mermaid_js() == MermaidScripts(latest=None, cached=OLD_BUNDLE)
    assert "cached" in md2pdf_log.text


def test_no_network_and_no_cache_is_a_dependency_error_naming_each_cdn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, {})

    with pytest.raises(DependencyError) as exc_info:
        load_mermaid_js()

    for url in MERMAID_JS_URLS:
        assert url in str(exc_info.value)


# --- Rendering in the page ---


class _PageError(Exception):
    pass


def _install_fake_browser(monkeypatch: pytest.MonkeyPatch, *, loads, render) -> list[list]:  # noqa: ANN001
    """A Playwright async stand-in. `loads(script)` says whether a script defines
    `mermaid`; `render(id, code)` plays mermaid.render and may be a coroutine."""
    calls: list[list] = []

    class _Page:
        script = None

        async def set_content(self, html: str) -> None:  # noqa: ARG002
            self.script = None

        async def add_script_tag(self, *, content: str) -> None:
            self.script = content

        async def evaluate(self, expression: str, arg=None):  # noqa: ANN001
            if arg is None:  # mermaid.initialize
                if not loads(self.script):
                    raise _PageError("Page.evaluate: ReferenceError: mermaid is not defined")
                return None
            calls.append(arg)
            result = render(*arg)
            return await result if asyncio.iscoroutine(result) else result

        async def close(self) -> None:
            return None

    class _Browser:
        async def new_page(self) -> _Page:
            return _Page()

        async def close(self) -> None:
            return None

    class _Chromium:
        async def launch(self, *, headless: bool) -> _Browser:  # noqa: ARG002
            return _Browser()

    class _Playwright:
        chromium = _Chromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):  # noqa: ANN002
            return False

    async_api = types.ModuleType("playwright.async_api")
    async_api.Error = _PageError
    async_api.async_playwright = _Playwright
    package = types.ModuleType("playwright")
    package.async_api = async_api
    monkeypatch.setitem(sys.modules, "playwright", package)
    monkeypatch.setitem(sys.modules, "playwright.async_api", async_api)
    return calls


def _block(index: int, line: int) -> DiagramBlock:
    return DiagramBlock(kind="mermaid", code="graph TD\n  A --> B", index=index, source_line=line)


def _svg(id_: str, code: str) -> str:  # noqa: ARG001
    return f'<svg id="{id_}"></svg>'


def test_each_block_gets_its_own_element_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mermaid scopes each SVG's styles to its id, so two diagrams must not share one."""
    _install_fake_browser(monkeypatch, loads=lambda s: True, render=_svg)

    svgs = render_mermaid_svgs(
        [_block(0, 3), _block(2, 9)], scripts=MermaidScripts(BUNDLE, None), timeout=5
    )

    assert svgs == {0: '<svg id="mermaid-0"></svg>', 2: '<svg id="mermaid-2"></svg>'}


def test_the_fetched_bundle_is_cached_once_it_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    _cache(OLD_BUNDLE)
    _install_fake_browser(monkeypatch, loads=lambda s: True, render=_svg)

    render_mermaid_svgs([_block(0, 1)], scripts=MermaidScripts(BUNDLE, OLD_BUNDLE), timeout=5)

    assert mermaid_js_cache_path().read_text(encoding="utf-8") == BUNDLE


def test_a_fetched_page_that_is_not_mermaid_falls_back_and_keeps_the_cache(
    monkeypatch: pytest.MonkeyPatch, md2pdf_log
) -> None:
    """A block page answering 200 used to overwrite the cache, after which every
    run, online or not, failed with an unexpected error."""
    _cache(OLD_BUNDLE)
    _install_fake_browser(monkeypatch, loads=lambda s: s != BLOCK_PAGE, render=_svg)

    svgs = render_mermaid_svgs(
        [_block(0, 1)], scripts=MermaidScripts(BLOCK_PAGE, OLD_BUNDLE), timeout=5
    )

    assert svgs == {0: '<svg id="mermaid-0"></svg>'}
    assert mermaid_js_cache_path().read_text(encoding="utf-8") == OLD_BUNDLE
    assert "cached copy" in md2pdf_log.text


def test_nothing_that_loads_is_a_dependency_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_browser(monkeypatch, loads=lambda s: False, render=_svg)

    with pytest.raises(DependencyError, match="mermaid is not defined"):
        render_mermaid_svgs([_block(0, 1)], scripts=MermaidScripts(BLOCK_PAGE, None), timeout=5)


def test_a_render_that_never_returns_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """The in-page timer could not interrupt a synchronous loop; the wait now
    happens outside the page."""

    async def _hang(id_: str, code: str) -> str:  # noqa: ARG001
        await asyncio.sleep(5)  # long past the 1 s limit, short enough to fail fast
        return ""

    _install_fake_browser(monkeypatch, loads=lambda s: True, render=_hang)

    with pytest.raises(DiagramRenderError, match="Timed out after 1 seconds"):
        render_mermaid_svgs([_block(4, 7)], scripts=MermaidScripts(BUNDLE, None), timeout=1)


def test_mermaid_error_keeps_its_message_and_drops_stack_and_call_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail(id_: str, code: str) -> str:  # noqa: ARG001
        raise _PageError(
            "Page.evaluate: MermaidError: Error at line 2, column 8: Expected a node id\n"
            "2 |   A -->\n"
            "  |        ^\n"
            "    at du (<anonymous>:329:75)\n"
            "    at async eval (<anonymous>:4:19)\n"
            "Call log:\n  - evaluating"
        )

    _install_fake_browser(monkeypatch, loads=lambda s: True, render=_fail)

    with pytest.raises(DiagramRenderError) as exc_info:
        render_mermaid_svgs([_block(1, 12)], scripts=MermaidScripts(BUNDLE, None), timeout=5)

    message = str(exc_info.value)
    assert "mermaid diagram #1 (line 12)" in message
    assert "Error at line 2, column 8" in message
    assert "2 |   A -->" in message
    assert " at du " not in message
    assert "Call log" not in message


def test_output_that_is_not_an_svg_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_browser(monkeypatch, loads=lambda s: True, render=lambda i, c: "<div/>")

    with pytest.raises(DiagramRenderError, match="not a valid SVG"):
        render_mermaid_svgs([_block(0, 1)], scripts=MermaidScripts(BUNDLE, None), timeout=5)
