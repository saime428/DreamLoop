from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path


def _squash(text: str) -> str:
    """Whitespace-insensitive form so assertions survive reformatting."""
    return re.sub(r"\s+", "", text)


def _css_blocks(css: str, selector: str) -> list[str]:
    """Declaration blocks of every rule whose selector list contains `selector`."""
    escaped = r"\s*".join(re.escape(part) for part in selector.split())
    return [
        match.group(1)
        for match in re.finditer(escaped + r"(?![\w-])[^{}]*\{([^{}]*)\}", css)
    ]


def _assert_declares(css: str, selector: str, declaration: str) -> None:
    blocks = _css_blocks(css, selector)
    assert blocks, f"CSS rule not found: {selector}"
    needle = _squash(declaration)
    assert any(needle in _squash(block) for block in blocks), (
        f"{selector} does not declare {declaration}"
    )


def _oklch_to_srgb(lightness: float, chroma: float, hue_deg: float) -> tuple[int, int, int]:
    hue = math.radians(hue_deg)
    a = chroma * math.cos(hue)
    b = chroma * math.sin(hue)
    l_ = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    channels = (
        +4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
        -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
        -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_,
    )

    def gamma(value: float) -> float:
        value = min(max(value, 0.0), 1.0)
        return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055

    return tuple(round(gamma(value) * 255) for value in channels)


def _contrast(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    def luminance(rgb: tuple[int, int, int]) -> float:
        def linear(channel: float) -> float:
            channel /= 255
            return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

        r, g, b = (linear(channel) for channel in rgb)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    lighter, darker = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def test_readme_leads_with_local_first_positioning_and_fast_start():
    text = Path("README.md").read_text(encoding="utf-8")
    first_screen = text[:2400]

    assert "docs/assets/detail-analysis-screenshot.jpg" in first_screen
    assert "docs/assets/dashboard-screenshot.jpg" in first_screen
    assert "docs/assets/settings-privacy-screenshot.jpg" in text
    assert "docs/assets/gallery-screenshot.jpg" in text
    assert "docs/assets/cli-demo.gif" in text
    assert "actions/workflows/ci.yml/badge.svg" in first_screen
    assert "img.shields.io/pypi/v/dreamloop" in first_screen
    assert "img.shields.io/pypi/pyversions/dreamloop" in first_screen
    assert "[English](README.md) | [中文](README.zh-CN.md)" in first_screen
    assert "Your dreams have patterns. DreamLoop finds them locally." in first_screen
    assert "What You Get" in text
    assert "Private local journal" in text
    assert "AI interpretation" in text
    assert "Visual memory" in text
    assert "Runs fully local. Your data never leaves your machine." in first_screen
    assert "Free with Ollama." in first_screen
    assert "CLI-first" in first_screen
    assert "git clone https://github.com/saime428/DreamLoop.git" in first_screen
    assert "uv sync --extra dev" in first_screen
    assert "uv run dreamloop init" in first_screen
    assert "pipx install dreamloop" in first_screen
    assert "dreamloop export --format markdown" in text
    assert "Advanced Setup" in text
    assert "Future release assets" not in text
    assert "add terminal demo assets" not in text
    assert "cli-demo.cast" not in text


def test_readme_has_privacy_and_obsidian_roadmap_without_secret():
    text = Path("README.md").read_text(encoding="utf-8")

    assert "Privacy Promise" in text
    assert "Status" in text
    assert "Available now" in text
    assert "Next" in text
    assert "ghcr.io/saime428/dreamloop" in text
    assert "named volume" in text
    assert "secrets.env" in text
    assert "sk-" not in text


def test_chinese_readme_covers_local_first_loop_and_providers():
    text = Path("README.zh-CN.md").read_text(encoding="utf-8")
    first_screen = text[:2400]

    assert "DreamLoop" in text
    assert "docs/assets/detail-analysis-screenshot-zh.jpg" in first_screen
    assert "docs/assets/dashboard-screenshot-zh.jpg" in first_screen
    assert "docs/assets/settings-privacy-screenshot-zh.jpg" in text
    assert "docs/assets/gallery-screenshot-zh.jpg" in text
    assert "你能得到什么" in text
    assert "本地优先" in text
    assert "六页闭环" in text
    assert "Ollama" in text
    assert "DeepSeek" in text
    assert "Custom OpenAI-compatible" in text
    assert "隐私承诺" in text
    assert "高级设置" in text
    assert "当前可用" in text
    assert "named volume" in text
    assert "docs/assets/cli-demo.gif" in text
    assert "img.shields.io/pypi/v/dreamloop" in text
    assert "img.shields.io/pypi/pyversions/dreamloop" in text
    assert "git clone https://github.com/saime428/DreamLoop.git" in first_screen
    assert "uv run dreamloop web" in first_screen
    assert "pipx install dreamloop" in text
    assert "pipx install dreamloop" in first_screen
    assert "dreamloop export --format markdown" in text
    assert "sk-" not in text


def test_release_assets_and_docs_exist():
    screenshots = [
        Path("docs/assets/dashboard-screenshot.jpg"),
        Path("docs/assets/detail-analysis-screenshot.jpg"),
        Path("docs/assets/gallery-screenshot.jpg"),
        Path("docs/assets/settings-privacy-screenshot.jpg"),
        Path("docs/assets/dashboard-screenshot-zh.jpg"),
        Path("docs/assets/detail-analysis-screenshot-zh.jpg"),
        Path("docs/assets/gallery-screenshot-zh.jpg"),
        Path("docs/assets/settings-privacy-screenshot-zh.jpg"),
    ]
    cli_demo = Path("docs/assets/cli-demo.gif")
    social = Path("docs/assets/social-preview.png")
    demo_script = Path("docs/demo-recording.md")
    changelog = Path("CHANGELOG.md")
    workflow = Path(".github/workflows/ci.yml")

    for screenshot in screenshots:
        assert screenshot.exists()
        assert screenshot.stat().st_size > 30_000
        assert screenshot.read_bytes().startswith(b"\xff\xd8")
    assert cli_demo.exists()
    assert cli_demo.stat().st_size > 5_000
    assert social.exists()
    assert social.stat().st_size > 10_000
    assert "dreamloop init" in demo_script.read_text(encoding="utf-8")
    assert "v0.1.0" in changelog.read_text(encoding="utf-8")
    assert "uv run --extra dev pytest" in workflow.read_text(encoding="utf-8")


def test_dashboard_css_has_subtle_transitions_and_reduced_motion():
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")
    script = Path("src/dreamloop/static/app.js").read_text(encoding="utf-8")
    index = Path("src/dreamloop/templates/index.html").read_text(encoding="utf-8")
    web = Path("src/dreamloop/web.py").read_text(encoding="utf-8")

    assert "@keyframes dl-breathe" in css
    assert re.search(r"prefers-reduced-motion:\s*reduce", css)
    assert re.search(r"prefers-reduced-motion:\s*reduce", script)
    assert "IntersectionObserver" in script
    assert "font-variant-numeric:tabular-nums" in _squash(css)
    assert "::-webkit-scrollbar-thumb" in css
    assert "backdrop-filter" not in css
    assert "translateY(-2px)" not in css
    assert _css_blocks(css, ".constellation-map > .empty-state")
    assert "minmax(38px,1fr)" not in _squash(css)
    assert "align-content:start" in _squash(css)
    assert 'class="empty-state empty-state-illustrated"' in index
    assert index.count('class="empty-state-icon"') == 3
    assert re.search(r"v0\.1(?!\d)", web) is None
    assert _css_blocks(css, ".dashboard-hero h2")
    assert "font-size:clamp(2.25rem,4vw,3.25rem)" in _squash(css)


def test_page_background_layer_sits_behind_content_but_above_page_floor():
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")

    _assert_declares(css, ".dashboard::before", "z-index: 0")
    _assert_declares(css, ".dashboard::after", "z-index: 0")
    _assert_declares(css, ".dashboard > *", "z-index: 1")
    assert "opacity:var(--page-bg-opacity" in _squash(css)
    assert "var(--page-bg)" in css


def test_dashboard_css_uses_reference_violet_tokens_without_remote_fonts():
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")
    tokens = Path("src/dreamloop/static/tokens.css").read_text(encoding="utf-8")

    for token in (
        "--color-canvas",
        "--color-surface",
        "--color-accent",
        "--color-success",
        "--color-danger",
    ):
        assert re.search(re.escape(token) + r":\s*oklch\(", tokens), token
    assert "fonts.googleapis" not in css + tokens
    assert "@import" not in css + tokens
    assert "--violet" not in css + tokens
    assert "--cyan" not in css + tokens
    assert "--rose" not in css + tokens


def test_frontend_removes_neon_starfield_treatment():
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")
    index = Path("src/dreamloop/templates/index.html").read_text(encoding="utf-8")
    detail = Path("src/dreamloop/templates/detail.html").read_text(encoding="utf-8")

    assert "body::before" not in css
    assert ".star-field" not in css
    assert "star-field" not in index
    assert "star-field" not in detail
    assert "#8e63ff" not in css
    assert "#52e7d2" not in css
    assert "#ff6ba8" not in css


def test_frontend_prioritizes_capture_and_bundles_chinese_fonts():
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")
    index = Path("src/dreamloop/templates/index.html").read_text(encoding="utf-8")
    detail = Path("src/dreamloop/templates/detail.html").read_text(encoding="utf-8")
    font_dir = Path("src/dreamloop/static/fonts/noto")

    assert index.index("data-loading-button") < index.index('class="reflection-disclosure"')
    assert "autofocus" not in index
    assert 'aria-current="page"' in index
    assert 'aria-current="page"' in detail
    assert re.search(r'font-family:\s*"Noto Sans SC"', css)
    assert re.search(r'font-family:\s*"Noto Serif SC"', css)
    assert "grid-template-columns:minmax(0,1fr)280px" in _squash(css)
    assert (font_dir / "OFL.txt").exists()
    assert (font_dir / "OFL-NotoSerifSC.txt").exists()
    assert not Path("src/dreamloop/static/fonts/aptos").exists()
    assert Path("src/dreamloop/static/fonts/cascadia/OFL.txt").exists()


def test_bundled_noto_font_payloads_are_pinned():
    font_dir = Path("src/dreamloop/static/fonts/noto")
    expected_sizes = {
        "NotoSansSC-DreamLoop.woff2": 7_782_072,
        "NotoSerifSC-DreamLoop.woff2": 11_032_420,
    }
    expected_hashes = {
        "NotoSansSC-DreamLoop.woff2": "aef8c34277afad81ecd0227138a830263c0caea65b7aea66d1195395f097b55a",
        "NotoSerifSC-DreamLoop.woff2": "4ee9b0921ec9bd3f8b04587c7bc66c62731045e89d74eec054f37fc7a2d26383",
        "OFL.txt": "1c05c68c34f9708415aada51f17e1b0092d2cea709bf4a94cd38114f9e73d7d9",
        "OFL-NotoSerifSC.txt": "5e0da210fb04058a8c0087985d2d456b931c2579811a49655721d3cf0c36b6d6",
    }

    for name, expected_size in expected_sizes.items():
        assert (font_dir / name).stat().st_size == expected_size, name

    for name, expected in expected_hashes.items():
        payload = (font_dir / name).read_bytes()
        if name.endswith(".txt"):
            payload = payload.replace(b"\r\n", b"\n")
        digest = hashlib.sha256(payload).hexdigest()
        assert digest == expected, name


def test_frontend_uses_pinned_full_cmap_fonts_and_fluid_display_scale():
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")
    tokens = Path("src/dreamloop/static/tokens.css").read_text(encoding="utf-8")
    index = Path("src/dreamloop/templates/index.html").read_text(encoding="utf-8")
    detail = Path("src/dreamloop/templates/detail.html").read_text(encoding="utf-8")

    assert re.search(r'--font-display:\s*"Noto Serif SC",\s*serif', tokens)
    assert re.search(r'--font-body:\s*"Noto Sans SC",\s*sans-serif', tokens)
    assert re.search(r'--font-mono:\s*"Cascadia Mono",\s*"Noto Sans SC",\s*monospace', tokens)

    noto_urls = re.findall(r'url\("(/static/fonts/noto/[^"]+)"\)', css)
    assert len(noto_urls) == 2
    assert all("?v=" in url for url in noto_urls)

    for template in (index, detail):
        font_preloads = [
            tag
            for tag in re.findall(r'<link[^>]*rel="preload"[^>]*>', template)
            if 'as="font"' in tag
        ]
        assert len(font_preloads) == 2
        for url in noto_urls:
            path, _, version = url.partition("?")
            name = path.rsplit("/", 1)[-1]
            tag = next((item for item in font_preloads if name in item), None)
            assert tag is not None, f"missing font preload for {name}"
            assert "crossorigin" in tag
            assert f"?{version}" in tag

    assert "font-size:clamp(2.25rem,4vw,3.25rem)" in _squash(css)
    assert "font-size:10px" not in _squash(css)
    assert "font-size:11px" not in _squash(css)
    assert "letter-spacing:0.08em" not in _squash(css)
    assert "grid-template-columns:minmax(0,0.85fr)minmax(72px,1fr)28px" in _squash(css)
    _assert_declares(css, ".local-visual-card strong", "font-size: 24px")
    _assert_declares(css, ".local-visual-card strong", "line-height: 1.25")
    _assert_declares(css, ".local-visual-card strong", "overflow-wrap: anywhere")


def test_card_titles_are_line_clamped():
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")

    for selector, lines in ((".dream-card strong", 6), (".recent-row strong", 3)):
        _assert_declares(css, selector, "display: -webkit-box")
        _assert_declares(css, selector, "-webkit-box-orient: vertical")
        _assert_declares(css, selector, f"-webkit-line-clamp: {lines}")
        _assert_declares(css, selector, "overflow: hidden")


def test_heatmap_cell_ink_meets_wcag_aa():
    tokens = Path("src/dreamloop/static/tokens.css").read_text(encoding="utf-8")
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")

    def rgb_token(name: str) -> tuple[int, int, int]:
        match = re.search(re.escape(name) + r":\s*rgb\((\d+)\s+(\d+)\s+(\d+)\)", tokens)
        assert match, name
        return tuple(int(value) for value in match.groups())

    def oklch_token(name: str) -> tuple[int, int, int]:
        match = re.search(
            re.escape(name) + r":\s*oklch\(([\d.]+)%\s+([\d.]+)\s+([\d.]+)\)", tokens
        )
        assert match, name
        lightness, chroma, hue = (float(value) for value in match.groups())
        return _oklch_to_srgb(lightness / 100, chroma, hue)

    heat = {level: rgb_token(f"--color-heat-{level}") for level in range(5)}
    text = oklch_token("--color-text")
    text_soft = oklch_token("--color-text-soft")
    muted = oklch_token("--color-muted")
    dark_ink = oklch_token("--color-canvas")

    # style.css maps cell ink per level; every pair must hold WCAG AA (>= 4.5:1).
    _assert_declares(css, ".heat-level-1", "color: var(--text-soft)")
    _assert_declares(css, ".heat-level-2", "color: var(--text-soft)")
    _assert_declares(css, ".heat-level-3", "color: var(--text)")
    _assert_declares(css, ".heat-level-4", "color: var(--ink)")
    _assert_declares(css, ".heat-level-4 strong", "color: var(--ink)")

    pairs = [
        (muted, heat[0]),  # base .heat-cell span colour on empty cells
        (text, heat[0]),  # .heat-cell strong
        (text_soft, heat[1]),
        (text, heat[1]),
        (text_soft, heat[2]),
        (text, heat[2]),
        (text, heat[3]),
        (dark_ink, heat[4]),
    ]
    for fg, bg in pairs:
        assert _contrast(fg, bg) >= 4.5, (fg, bg, _contrast(fg, bg))


def test_templates_expose_skip_link_to_main_content():
    css = Path("src/dreamloop/static/style.css").read_text(encoding="utf-8")
    index = Path("src/dreamloop/templates/index.html").read_text(encoding="utf-8")
    detail = Path("src/dreamloop/templates/detail.html").read_text(encoding="utf-8")

    for template in (index, detail):
        skip = re.search(r'<a class="skip-link" href="#main-content">', template)
        assert skip is not None
        assert skip.start() < template.index("<div class=\"app-frame")
        main_tag = re.search(r"<main[^>]*>", template).group(0)
        assert 'id="main-content"' in main_tag
        assert 'tabindex="-1"' in main_tag
    _assert_declares(css, ".skip-link", "position: fixed")
    assert _css_blocks(css, ".skip-link:focus")


def test_loading_forms_reset_after_bfcache_restore():
    script = Path("src/dreamloop/static/app.js").read_text(encoding="utf-8")
    index = Path("src/dreamloop/templates/index.html").read_text(encoding="utf-8")
    detail = Path("src/dreamloop/templates/detail.html").read_text(encoding="utf-8")

    assert "[data-loading-form]" in script
    assert "data-loading-skip" in script
    assert "pageshow" in script
    assert "event.persisted" in script
    for template in (index, detail):
        # the shared script owns the behavior; no inline duplicates left
        assert "[data-loading-form]" not in template
