"""Shared glass treatment for generated and archived Spike Journal articles."""
from __future__ import annotations

import html
from pathlib import Path
import re


_ROOT = Path(__file__).resolve().parent
_GLASS_TOKENS = _ROOT / "practice" / "glass.css"
_ARTICLE_CSS = _ROOT / "practice" / "article.css"
_STYLE_ID = "spike-journal-article-glass-css"
_SCRIPT_ID = "spike-journal-article-glass-behavior"
_BODY_CLASS = "journal-article-glass"
_DEFAULT_STYLESHEET = "/article.css"

_BODY_TAG = re.compile(r"<body\b[^>]*>", re.IGNORECASE)
_ARTICLE_TAG = re.compile(r"<article\b(?=[^>]*\banimate-in\b)[^>]*>", re.IGNORECASE)
_STYLESHEET_LINK = re.compile(
    rf'<link\b(?=[^>]*\bid=["\']{re.escape(_STYLE_ID)}["\'])[^>]*>',
    re.IGNORECASE,
)
_BEHAVIOR_SCRIPT = """<script id="spike-journal-article-glass-behavior">
(() => {
  const root = document.documentElement;
  const searchButton = document.getElementById('openSearchBtn');
  const searchModal = document.getElementById('searchModal');
  const syncSearchState = () => {
    if (!searchButton || !searchModal) return;
    const expanded = !searchModal.classList.contains('hidden');
    if (!expanded && searchModal.contains(document.activeElement)) searchButton.focus();
    searchButton.setAttribute('aria-expanded', String(expanded));
    searchModal.setAttribute('aria-hidden', String(!expanded));
  };
  if (searchModal) {
    const searchObserver = new MutationObserver(syncSearchState);
    searchObserver.observe(searchModal, { attributes: true, attributeFilter: ['class'] });
  }
  syncSearchState();

  const themeButton = document.getElementById('themeToggleBtn');
  const syncThemeState = () => themeButton?.setAttribute('aria-pressed', String(root.classList.contains('dark')));
  themeButton?.addEventListener('click', () => requestAnimationFrame(syncThemeState));
  syncThemeState();
})();
</script>"""


def _with_body_class(body_tag: str) -> str:
    class_match = re.search(r'\bclass=(?P<quote>["\'])(?P<value>.*?)(?P=quote)', body_tag, re.IGNORECASE)
    if class_match:
        classes = class_match.group("value").split()
        if _BODY_CLASS not in classes:
            classes.append(_BODY_CLASS)
        value = " ".join(classes)
        return body_tag[:class_match.start("value")] + value + body_tag[class_match.end("value"):]
    return body_tag[:-1] + f' class="{_BODY_CLASS}">'


def _with_missing_attributes(tag: str, attributes: dict[str, str]) -> str:
    for name, value in attributes.items():
        if re.search(rf"\b{re.escape(name)}\s*=", tag, re.IGNORECASE):
            continue
        tag = tag[:-1] + f' {name}="{html.escape(value, quote=True)}">'
    return tag


def _add_id_attributes(document: str, element_id: str, attributes: dict[str, str]) -> str:
    pattern = re.compile(
        rf'<(?:button|input|div)\b(?=[^>]*\bid=["\']{re.escape(element_id)}["\'])[^>]*>',
        re.IGNORECASE,
    )
    return pattern.sub(lambda match: _with_missing_attributes(match.group(0), attributes), document, count=1)


def render_article_design(document: str, stylesheet_href: str = _DEFAULT_STYLESHEET) -> str:
    """Add the shared article stylesheet and body class without changing article content.

    This HTML-to-HTML transform is idempotent and safe for the generated article
    archive. It deliberately leaves trade data, chart controls, links, and body
    markup untouched so the same function can upgrade existing static pages.
    """
    if not _ARTICLE_TAG.search(document) or 'id="homeLayout"' in document:
        raise ValueError("Expected a generated Spike Journal article page")
    if "</head>" not in document or "</body>" not in document:
        raise ValueError("Expected a complete HTML document")

    body_match = _BODY_TAG.search(document)
    if not body_match:
        raise ValueError("Expected a body element")
    updated_body = _with_body_class(body_match.group(0))
    document = document[:body_match.start()] + updated_body + document[body_match.end():]

    href = html.escape(stylesheet_href, quote=True)
    stylesheet = f'<link id="{_STYLE_ID}" rel="stylesheet" href="{href}"/>'
    if _STYLESHEET_LINK.search(document):
        document = _STYLESHEET_LINK.sub(lambda _: stylesheet, document, count=1)
    else:
        document = document.replace("</head>", stylesheet + "\n</head>", 1)

    document = _add_id_attributes(document, "openSearchBtn", {
        "aria-label": "搜索历史手记",
        "aria-controls": "searchModal",
        "aria-expanded": "false",
        "aria-keyshortcuts": "Meta+K Control+K",
    })
    document = _add_id_attributes(document, "searchModal", {
        "role": "dialog",
        "aria-modal": "true",
        "aria-label": "搜索历史手记",
        "aria-hidden": "true",
    })
    document = _add_id_attributes(document, "searchInput", {"aria-label": "搜索历史手记"})
    document = _add_id_attributes(document, "closeSearchBtn", {"aria-label": "关闭搜索"})
    document = _add_id_attributes(document, "syncNowBtn", {"aria-label": "同步最新实盘数据"})
    document = _add_id_attributes(document, "themeToggleBtn", {
        "aria-label": "切换浅色/暗色主题",
        "aria-pressed": "false",
    })

    script_pattern = re.compile(rf'<script id="{re.escape(_SCRIPT_ID)}">.*?</script>', re.DOTALL)
    if script_pattern.search(document):
        document = script_pattern.sub(lambda _: _BEHAVIOR_SCRIPT, document, count=1)
    else:
        document = document.replace("</body>", _BEHAVIOR_SCRIPT + "\n</body>", 1)
    return document


def ensure_article_stylesheet(dist_dir: Path) -> Path:
    """Write one same-origin CSS asset containing shared glass tokens and article rules."""
    dist_dir.mkdir(parents=True, exist_ok=True)
    output = dist_dir / "article.css"
    contents = _GLASS_TOKENS.read_text(encoding="utf-8").rstrip()
    contents += "\n\n" + _ARTICLE_CSS.read_text(encoding="utf-8").lstrip()
    contents += "\n"
    if not output.exists() or output.read_text(encoding="utf-8") != contents:
        output.write_text(contents, encoding="utf-8")
    return output
