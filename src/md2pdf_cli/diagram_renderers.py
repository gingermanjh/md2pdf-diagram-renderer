from __future__ import annotations

from html import escape
from pathlib import Path
import shutil
import subprocess

from ._paths import plantuml_jar_path
from .config import RenderConfig
from .errors import DependencyError, DiagramRenderError
from .mermaid_renderer import MermaidScripts, render_mermaid_svgs
from .parser import DiagramBlock


def check_common_dependencies() -> None:
    messages: list[str] = []

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        messages.append(
            "Python dependency `playwright` is missing. Run `pip install playwright`."
        )
    else:
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                browser.close()
        except Exception:
            messages.append(
                "Playwright Chromium is not available. "
                "Run `python -m playwright install chromium`."
            )

    if messages:
        raise DependencyError(messages)


def check_plantuml_dependencies(jar: Path | None = None) -> Path:
    messages: list[str] = []

    if shutil.which("java") is None:
        messages.append("`java` is missing. Install Java 17+.")

    jar = jar or plantuml_jar_path()
    if not jar.exists():
        messages.append(
            f"PlantUML jar not found at {jar}. "
            "Run `md2pdf-bootstrap` to download it."
        )

    if messages:
        raise DependencyError(messages)

    return jar


def check_d2_dependencies() -> None:
    if shutil.which("d2") is None:
        raise DependencyError(
            [
                "`d2` is missing. Install D2 "
                "(`brew install d2`, or see https://d2lang.com/tour/install)."
            ]
        )


def check_runtime_dependencies(project_root: Path) -> Path:
    """Backward-compatible wrapper that checks all dependencies at once."""
    check_common_dependencies()
    jar = project_root / ".tools" / "plantuml.jar"
    return check_plantuml_dependencies(jar=jar)


def render_diagram_fragments(
    blocks: list[DiagramBlock],
    *,
    plantuml_jar: Path | None,
    config: RenderConfig,
    mermaid_scripts: MermaidScripts | None = None,
) -> dict[int, str]:
    rendered: dict[int, str] = {}

    mermaid_blocks = [block for block in blocks if block.kind == "mermaid"]
    mermaid_svgs: dict[int, str] = {}
    if mermaid_blocks:
        if mermaid_scripts is None:
            raise DiagramRenderError(
                kind="mermaid",
                index=mermaid_blocks[0].index,
                source_line=mermaid_blocks[0].source_line,
                command="mermaid.render (Playwright Chromium)",
                stderr="Mermaid script was not provided.",
            )
        mermaid_svgs = render_mermaid_svgs(
            mermaid_blocks, scripts=mermaid_scripts, timeout=config.timeout_seconds
        )

    for block in blocks:
        if block.kind == "ascii":
            rendered[block.index] = render_ascii_block(block)
            continue

        if block.kind == "mermaid":
            rendered[block.index] = _wrap_svg(
                mermaid_svgs[block.index], css_class="diagram-mermaid"
            )
            continue

        if block.kind == "plantuml":
            if plantuml_jar is None:
                raise DiagramRenderError(
                    kind="plantuml",
                    index=block.index,
                    source_line=block.source_line,
                    command="java -jar plantuml.jar",
                    stderr="PlantUML jar path was not provided.",
                )
            svg = _render_plantuml_svg(
                block=block,
                plantuml_jar=plantuml_jar,
                timeout=config.timeout_seconds,
            )
            rendered[block.index] = _wrap_svg(svg, css_class="diagram-plantuml")
            continue

        if block.kind == "d2":
            svg = _render_d2_svg(block=block, timeout=config.timeout_seconds)
            rendered[block.index] = _wrap_svg(svg, css_class="diagram-d2")
            continue

        raise DiagramRenderError(
            kind=block.kind,
            index=block.index,
            source_line=block.source_line,
            command="unsupported",
            stderr="Unsupported diagram kind",
        )

    return rendered


def render_ascii_block(block: DiagramBlock) -> str:
    content = escape(block.code.rstrip("\n"))
    return f'<pre class="ascii-diagram">{content}</pre>'


def _render_plantuml_svg(*, block: DiagramBlock, plantuml_jar: Path, timeout: int) -> str:
    command = [
        "java",
        # Without it, macOS starts AppKit for font metrics and the JVM can then wait
        # tens of seconds to exit after the SVG is already written.
        "-Djava.awt.headless=true",
        "-jar",
        str(plantuml_jar),
        "-tsvg",
        "-pipe",
        "-charset",
        "UTF-8",
    ]

    try:
        result = subprocess.run(
            command,
            input=block.code,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise DiagramRenderError(
            kind="plantuml",
            index=block.index,
            source_line=block.source_line,
            command=" ".join(command),
            stderr=f"Timed out after {timeout} seconds",
        ) from exc

    if result.returncode != 0:
        raise DiagramRenderError(
            kind="plantuml",
            index=block.index,
            source_line=block.source_line,
            command=" ".join(command),
            stderr=result.stderr or result.stdout,
        )

    svg = result.stdout
    if "<svg" not in svg or "</svg>" not in svg:
        raise DiagramRenderError(
            kind="plantuml",
            index=block.index,
            source_line=block.source_line,
            command=" ".join(command),
            stderr=result.stderr or "PlantUML output is not SVG.",
        )

    return svg


def _render_d2_svg(*, block: DiagramBlock, timeout: int) -> str:
    # `-` reads the source from stdin and writes the SVG to stdout.
    # `--scale=1` keeps width/height on the root <svg>: the default fit-to-screen
    # output has only a viewBox, which collapses to zero height inside <figure>.
    command = ["d2", "--scale=1", "--pad=20", "--stdout-format=svg", "-", "-"]

    try:
        result = subprocess.run(
            command,
            input=block.code,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise DiagramRenderError(
            kind="d2",
            index=block.index,
            source_line=block.source_line,
            command=" ".join(command),
            stderr=f"Timed out after {timeout} seconds",
        ) from exc

    if result.returncode != 0:
        raise DiagramRenderError(
            kind="d2",
            index=block.index,
            source_line=block.source_line,
            command=" ".join(command),
            stderr=result.stderr or result.stdout,
        )

    svg = result.stdout
    if "<svg" not in svg or "</svg>" not in svg:
        raise DiagramRenderError(
            kind="d2",
            index=block.index,
            source_line=block.source_line,
            command=" ".join(command),
            stderr=result.stderr or "D2 output is not SVG.",
        )

    return svg


def _wrap_svg(svg: str, *, css_class: str) -> str:
    return f'<figure class="diagram {css_class}">{svg}</figure>'
