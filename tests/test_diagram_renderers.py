import re
import shutil
import subprocess

import pytest

from md2pdf_cli.config import RenderConfig
from md2pdf_cli.diagram_renderers import render_ascii_block, render_diagram_fragments
from md2pdf_cli.errors import DiagramRenderError
from md2pdf_cli.parser import DiagramBlock


def test_ascii_rendering_escapes_html_characters() -> None:
    block = DiagramBlock(
        kind="ascii",
        code="<api> & <worker>\n",
        index=0,
        source_line=1,
    )

    html = render_ascii_block(block)

    assert "<pre class=\"ascii-diagram\">" in html
    assert "&lt;api&gt; &amp; &lt;worker&gt;" in html
    assert html.endswith("</pre>")


def _fake_run(returncode: int, stdout: str, stderr: str = ""):
    def _run(command, **kwargs):  # noqa: ANN001, ANN003
        return subprocess.CompletedProcess(command, returncode, stdout, stderr)

    return _run


def test_d2_block_is_wrapped_as_svg_figure(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(
        "md2pdf_cli.diagram_renderers.subprocess.run",
        _fake_run(0, "<svg><text>a</text></svg>"),
    )
    block = DiagramBlock(kind="d2", code="a -> b\n", index=0, source_line=1)

    rendered = render_diagram_fragments(
        [block], temp_dir=tmp_path, plantuml_jar=None, config=RenderConfig()
    )

    assert rendered[0] == '<figure class="diagram diagram-d2"><svg><text>a</text></svg></figure>'


def test_d2_compile_error_raises_with_source_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr(
        "md2pdf_cli.diagram_renderers.subprocess.run",
        _fake_run(1, "", "err: failed to compile -: -:1:9: maps must be terminated with }"),
    )
    block = DiagramBlock(kind="d2", code="a -> b: {\n", index=2, source_line=7)

    with pytest.raises(DiagramRenderError) as exc_info:
        render_diagram_fragments(
            [block], temp_dir=tmp_path, plantuml_jar=None, config=RenderConfig()
        )

    message = str(exc_info.value)
    assert "maps must be terminated" in message
    assert "d2 diagram #2 (line 7)" in message


@pytest.mark.skipif(shutil.which("d2") is None, reason="Missing command: d2")
def test_real_d2_svg_root_carries_a_size(tmp_path) -> None:
    # A root <svg> with only a viewBox collapses to zero height in the PDF.
    block = DiagramBlock(kind="d2", code="a -> b\n", index=0, source_line=1)

    rendered = render_diagram_fragments(
        [block], temp_dir=tmp_path, plantuml_jar=None, config=RenderConfig()
    )

    root = re.search(r"<svg[^>]*>", rendered[0]).group(0)
    assert re.search(r'\swidth="\d', root)
    assert re.search(r'\sheight="\d', root)
