from __future__ import annotations

import base64
import logging
from pathlib import Path

import pytest

from md2pdf_cli.images import inline_local_images
from md2pdf_cli.parser import parse_markdown

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
PNG = b"\x89PNG\r\n\x1a\nfake"


def _data_uri(mime: str, data: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _html(markdown: str) -> str:
    return parse_markdown(markdown).html_body


@pytest.fixture
def md2pdf_log(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture):
    monkeypatch.setattr(logging.getLogger("md2pdf"), "propagate", True)
    caplog.set_level(logging.WARNING, logger="md2pdf")
    return caplog


def test_relative_image_is_inlined_from_the_markdown_folder(tmp_path: Path) -> None:
    """The PDF page has no base URL, so a relative src used to print as a broken image."""
    (tmp_path / "flow.svg").write_bytes(SVG)

    html = inline_local_images(_html("![flow](flow.svg)"), tmp_path)

    assert f'src="{_data_uri("image/svg+xml", SVG)}"' in html


def test_korean_names_and_spaces_survive_markdown_it_percent_encoding(tmp_path: Path) -> None:
    (tmp_path / "그림").mkdir()
    (tmp_path / "그림" / "흐름 도.png").write_bytes(PNG)

    html = inline_local_images(_html("![흐름](<그림/흐름 도.png>)"), tmp_path)

    assert _data_uri("image/png", PNG) in html


def test_raw_html_img_with_single_quotes_is_inlined(tmp_path: Path) -> None:
    (tmp_path / "raw.png").write_bytes(PNG)

    html = inline_local_images(_html("<img src='raw.png' width=50>"), tmp_path)

    assert f"src='{_data_uri('image/png', PNG)}'" in html
    assert "width=50" in html


def test_absolute_and_file_url_sources_are_inlined(tmp_path: Path) -> None:
    image = tmp_path / "abs.png"
    image.write_bytes(PNG)

    html = inline_local_images(
        f'<img src="{image}"><img src="{image.as_uri()}">', Path("/nowhere")
    )

    assert html.count(_data_uri("image/png", PNG)) == 2


def test_remote_and_data_sources_are_left_alone(tmp_path: Path) -> None:
    html = '<img src="https://example.com/a.png"><img src="data:image/png;base64,AA==">'

    assert inline_local_images(html, tmp_path) == html


def test_a_missing_image_is_left_as_is_with_a_warning(tmp_path: Path, md2pdf_log) -> None:
    html = _html("![gone](gone.png)")

    assert inline_local_images(html, tmp_path) == html
    assert "gone.png" in md2pdf_log.text


def test_a_file_that_is_not_an_image_is_not_inlined(tmp_path: Path, md2pdf_log) -> None:
    (tmp_path / "notes.txt").write_text("secret")
    html = '<img src="notes.txt">'

    assert inline_local_images(html, tmp_path) == html
    assert "Not an image" in md2pdf_log.text
