# md2pdf Diagram Renderer

`mermaid`, `plantuml`, `d2`, `ascii` fenced code block이 포함된 Markdown 파일을 고품질 PDF로 렌더링하는 Python CLI입니다. 한글 타이포그래피를 기본 지원합니다. Node.js는 쓰지 않으며, 다이어그램이 없는 문서는 Java 없이도 변환할 수 있습니다.

## Features

- 단일 Markdown → 단일 PDF 변환
- 다이어그램 블록 지원
  - ```` ```mermaid ```` — Flowchart, Sequence, Class, State, ER, Gantt, Pie, Gitgraph
  - ```` ```plantuml ```` — Sequence, Class, Activity, Component, State, Object, Use Case
  - ```` ```d2 ```` — 아키텍처, 컨테이너 중첩, 흐름 (기본 레이아웃 dagre)
  - ```` ```ascii ```` — 그대로 monospace 렌더링
- **Lazy 의존성 체크** — 문서에 포함된 다이어그램 종류만 검사
  - Mermaid 블록 없으면 → Mermaid 스크립트를 받지 않음
  - PlantUML 블록 없으면 → Java/plantuml.jar 불필요
  - D2 블록 없으면 → d2 CLI 불필요
  - 다이어그램 없는 순수 Markdown → Playwright만 필요
- **로컬 이미지** — `![](그림/a.svg)`, `<img src="a.png">`처럼 Markdown 파일 기준 상대 경로·절대 경로 이미지를 PDF에 넣음. 원격(`https://`)과 `data:` 이미지는 브라우저가 그대로 불러옴
- 한글 최적화 CSS (Apple SD Gothic Neo, Noto Sans KR, D2Coding)
- GitHub 스타일 테이블 (zebra striping, header 배경색)
- Blockquote 파란 accent, 코드 블록 syntax 스타일링
- `page-break-inside: avoid` (테이블, 코드 블록, 다이어그램)
- **전역 설치** — `uv tool install`로 어디서든 `md2pdf` 실행 가능
- `-o` 생략 시 입력 파일과 같은 위치에 `.pdf` 자동 생성

## Architecture

```
Markdown ──▶ Parser ──▶ Diagram Renderer ──▶ HTML Builder ──▶ PDF Renderer
               │              │                    │               │
          markdown-it    mermaid.js (Chromium)  Jinja2        Playwright
                         plantuml.jar (java)                  Chromium
                         d2 (stdin -> SVG)
                         ascii (HTML escape)
```

**렌더링 파이프라인:**

1. `parser.py` — markdown-it-py로 토큰화, 다이어그램 블록을 placeholder로 치환
2. `diagram_renderers.py` — 각 다이어그램을 SVG로 렌더링 (Mermaid: PDF용 Playwright Chromium 안에서 `mermaid.render`, PlantUML: java -jar pipe, D2: d2 CLI pipe, ASCII: HTML escape)
3. `html_builder.py` — Jinja2 템플릿 + CSS로 HTML 문서 조립, placeholder를 SVG `<figure>`로 교체
4. `pdf_renderer.py` — Playwright Chromium headless로 HTML → PDF 변환

## Requirements

| 도구 | 필요 조건 | 설치 확인 |
|------|----------|----------|
| Python 3.10+ | 항상 | `python3 --version` |
| uv | 설치 및 프로젝트 관리 | `uv --version` |
| Playwright Chromium | 항상 | `playwright install chromium` |
| 네트워크 (첫 실행) | Mermaid 블록 있을 때 | 최신 `mermaid.min.js`를 CDN에서 받음. 받지 못하거나 받은 것이 Mermaid가 아니면, 마지막으로 브라우저에서 불러진 사본 사용 |
| Java 17+ | PlantUML 블록 있을 때 | `java --version` |
| PlantUML JAR | PlantUML 블록 있을 때 | `md2pdf-bootstrap` |
| d2 | D2 블록 있을 때 | `d2 --version` (`brew install d2`) |

## Install

```bash
# 전역 설치 (어디서든 md2pdf 실행 가능)
uv tool install /path/to/md2pdf-diagram-renderer

# Playwright 브라우저 설치
playwright install chromium

# (PlantUML 사용 시) JAR 다운로드 → ~/.local/share/md2pdf/plantuml.jar
md2pdf-bootstrap

# (D2 사용 시)
brew install d2
```

설치 후 `md2pdf`, `md2pdf-bootstrap` 두 개의 CLI가 PATH에 추가됩니다.

### 개발 환경

```bash
# 프로젝트 클론 후 의존성 설치
uv sync --extra dev

# 로컬 개발 실행
uv run md2pdf input.md -o output.pdf
```

## CLI

```bash
md2pdf <input.md> [-o <output.pdf>] [options]
```

### Options

| 옵션 | 기본값 | 설명 |
|------|--------|------|
| `-o, --output` | `<input>.pdf` | 출력 PDF 경로 (생략 시 입력 파일 옆에 생성) |
| `--page-size` | `Letter` | PDF 페이지 크기 (`Letter`, `A4`) |
| `--margin-top` | `0.5in` | 상단 여백 (in, cm, mm, px) |
| `--margin-right` | `0.5in` | 우측 여백 |
| `--margin-bottom` | `0.5in` | 하단 여백 |
| `--margin-left` | `0.5in` | 좌측 여백 |
| `--timeout-seconds` | `60` | 다이어그램별 타임아웃 (초) |
| `--verbose` | off | 디버그 로깅 활성화 |

### Examples

```bash
# 기본 변환 (output: ./input.pdf)
md2pdf input.md

# A4 + 커스텀 여백
md2pdf report.md -o report.pdf --page-size A4 --margin-top 1cm --margin-bottom 1cm

# 다이어그램이 없는 문서 (Java 불필요)
md2pdf notes.md -o notes.pdf

# 디버그 모드
md2pdf complex.md -o complex.pdf --verbose
```

## Example Markdown

````markdown
# Diagram Demo

일반 텍스트와 다이어그램을 혼합한 예시입니다.

```mermaid
graph TD
  A[Start] --> B{Ready?}
  B -->|Yes| C[Run]
  B -->|No| D[Stop]
```

```plantuml
@startuml
Alice -> Bob: Hello
Bob --> Alice: Hi
@enduml
```

```d2
api: API 서버
db: 데이터베이스 {shape: cylinder}
api -> db: 쿼리
```

```ascii
+--------+
|  API   |
+---+----+
    |
+---v----+
| Worker |
+--------+
```
````

## Project Structure

```
md2pdf-diagram-renderer/
├── src/md2pdf_cli/
│   ├── __init__.py            # Public API: render_markdown_to_pdf()
│   ├── _paths.py              # 패키지 기준 경로 해석
│   ├── _bootstrap.py          # PlantUML JAR 다운로드 (md2pdf-bootstrap)
│   ├── cli.py                 # Typer CLI 엔트리포인트
│   ├── config.py              # RenderConfig / RenderResult dataclass
│   ├── diagram_renderers.py   # Mermaid, PlantUML, D2, ASCII 렌더링
│   ├── errors.py              # 예외 계층 + exit code
│   ├── html_builder.py        # Jinja2 HTML 문서 조립
│   ├── logging_utils.py       # 로깅 설정
│   ├── mermaid_renderer.py    # 최신 mermaid.js를 받아 Chromium 안에서 렌더링
│   ├── images.py              # 로컬 이미지를 data URI로 넣음
│   ├── parser.py              # Markdown 파싱 + 다이어그램 추출
│   ├── pdf_renderer.py        # Playwright PDF 생성
│   ├── assets/
│   │   └── default.css        # 한글 타이포그래피 CSS (wheel에 번들)
│   └── templates/
│       └── base.html          # Jinja2 HTML 템플릿 (wheel에 번들)
├── scripts/
│   └── bootstrap_tools.py     # PlantUML JAR 다운로드 (레거시)
├── tests/
│   ├── integration/           # 통합 테스트 (외부 도구 필요)
│   ├── test_cli.py
│   ├── test_dependencies.py
│   ├── test_diagram_renderers.py
│   ├── test_errors.py
│   ├── test_html_builder.py
│   ├── test_parser.py
│   └── test_paths.py
├── pyproject.toml             # hatchling 빌드 + 프로젝트 설정
├── uv.lock                    # 재현 가능한 의존성 lock
└── .python-version            # Python 3.14
```

### 데이터 저장 위치

| 항목 | 경로 |
|------|------|
| PlantUML JAR | `~/.local/share/md2pdf/plantuml.jar` |
| Mermaid 스크립트 (마지막으로 브라우저에서 불러진 사본) | `~/.local/share/md2pdf/mermaid.min.js` |
| CSS/템플릿 | 패키지 내부 (wheel에 번들) |

## Error Codes

| 코드 | 의미 | 일반적 원인 |
|------|------|------------|
| `0` | 성공 | — |
| `2` | 의존성 오류 | java/d2/playwright/plantuml.jar 미설치, Mermaid를 받지 못했고 사본도 없음 |
| `3` | 다이어그램 렌더링 오류 | Mermaid/PlantUML/D2 문법 오류 |
| `4` | 입력/파싱 오류 | 파일 없음, UTF-8 아님, 마크다운 파싱 실패 |
| `5` | PDF 렌더링 오류 | Playwright/Chromium 장애 |

## Troubleshooting

### `plantuml.jar not found` (exit code 2)

```bash
md2pdf-bootstrap
```

### `Playwright Chromium is not available` (exit code 2)

```bash
playwright install chromium
```

### Mermaid 렌더링 실패 (exit code 3)

- 오류 메시지의 `Error at line N, column M`은 Mermaid 블록 안에서의 위치입니다
- Mermaid 문법을 [mermaid.live](https://mermaid.live)에서 먼저 검증
- 항상 최신 Mermaid를 쓰므로, 예전에 그려지던 블록이 새 버전에서 깨질 수 있습니다

### `Could not fetch Mermaid and no cached copy exists` (exit code 2)

CDN(jsDelivr, unpkg)에 닿지 못했고 받아 둔 사본도 없습니다. 네트워크가 되는 곳에서 Mermaid 문서를 한 번 변환하면 `~/.local/share/md2pdf/mermaid.min.js`가 생기고, 그다음부터는 오프라인에서도 그 사본으로 그립니다. CDN마다 15초를 기다린 뒤 사본으로 넘어갑니다.

프록시는 `HTTPS_PROXY` 환경 변수와 OS에 직접 적은 프록시 주소만 따릅니다. 자동 프록시 구성(PAC 파일)은 해석하지 않으니, PAC만 쓰는 네트워크라면 `HTTPS_PROXY`를 지정하세요.

`Mermaid did not load in the browser`는 받은 파일이 Mermaid가 아니었다는 뜻입니다(프록시 차단 페이지 등). 이런 파일은 사본을 덮어쓰지 않습니다.

### PlantUML 렌더링 실패 (exit code 3)

- PlantUML 문법을 [plantuml.com](https://www.plantuml.com/plantuml)에서 검증
- Java 17+ 설치 확인: `java --version`

### D2 렌더링 실패 (exit code 3)

- 오류 메시지의 `-:줄:열`은 D2 블록 안에서의 위치입니다
- [play.d2lang.com](https://play.d2lang.com)에서 문법 검증

### 이미지가 깨진 아이콘으로 나오는 경우

`[WARNING] Image not found, left as is: <경로>`가 함께 나왔다면 그 경로에 파일이 없습니다. 상대 경로는 Markdown 파일이 있는 폴더 기준입니다(명령을 실행한 폴더가 아님). `Not an image type`은 확장자가 이미지가 아닌 파일이라 넣지 않았다는 뜻입니다.

### 한글이 깨지는 경우

CSS가 시스템 폰트를 사용합니다:
- macOS: Apple SD Gothic Neo (기본 내장)
- Linux/Windows: [Noto Sans KR](https://fonts.google.com/noto/specimen/Noto+Sans+KR) 설치 필요

## Tests

```bash
# 단위 테스트 (외부 도구 불필요)
uv run pytest

# 통합 테스트 (Java, Playwright, 네트워크 필요)
RUN_MD2PDF_INTEGRATION=1 uv run pytest -m integration

# 전체 + verbose
RUN_MD2PDF_INTEGRATION=1 uv run pytest -v
```

## Library Usage

CLI 외에 Python 라이브러리로도 사용할 수 있습니다:

```python
from pathlib import Path
from md2pdf_cli import RenderConfig, render_markdown_to_pdf

result = render_markdown_to_pdf(
    input_path=Path("input.md"),
    output_path=Path("output.pdf"),
    config=RenderConfig(page_size="A4"),
)
print(f"렌더링 완료: {result.output_path} ({result.rendered_diagram_count}개 다이어그램, {result.elapsed_ms}ms)")
```