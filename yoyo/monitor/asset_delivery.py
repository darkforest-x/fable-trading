"""Content-version public code for edge reuse; live/account responses stay no-store.

Only matching immutable JS/CSS URLs enter a shared cache. HTML and unversioned
resources remain fresh, including the small inline pre-paint/startup scripts.
"""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

VISION_CODE = frozenset({"chart-tools.js", "chart-tools.css", "vendor/lightweight-charts.standalone.production.js"})
BOOT_PATH = "/static/workspace-boot.js"
DEFERRED = re.compile(r'<script defer(?:="")? src="(/(?:static|vision-assets)/[^"?]+)"></script>')
STYLE_LINK = re.compile(r'<link\b(?=[^>]*\brel="stylesheet")(?=[^>]*\bhref="(/(?:static|vision-assets)/[^"?]+)(?:\?[^"]*)?")[^>]*>')
STYLE_GROUPS = ('base', 'shell', 'polish')
MODULE_BUNDLE_GROUPS = ('signals', 'monday-fib', 'yolo-detect', 'paper-desk')


@lru_cache(maxsize=512)
def _digest(path: str, mtime: int, size: int) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()[:20]


def version(path: Path) -> str:
    stat = path.stat()
    return _digest(str(path), stat.st_mtime_ns, stat.st_size)


def vision_root(root: Path) -> Path:
    return root.parent.parent / "vision_research" / "static"


def coin_root(root: Path) -> Path:
    """Reuse the existing verified public artwork, without copying app assets."""
    return root.parent.parent / "discipline_app" / "mobile" / "src" / "assets" / "coins"


@lru_cache(maxsize=32)
def _bundle(sources: tuple) -> tuple[str, str]:
    # Preserve the original execution order and script boundaries. No minifier
    # or external dependency is needed; gzip compresses the combined response.
    code = '\n'.join(';\n' + Path(path).read_text() for path, _, _ in sources)
    return code, sha256(code.encode()).hexdigest()[:20]


def boot_bundle(root: Path) -> tuple[str, str]:
    sources = []
    for url in DEFERRED.findall((root/'index.html').read_text()):
        base = root if url.startswith('/static/') else vision_root(root)
        relative = url.split('/', 2)[2]
        path = (base/relative).resolve()
        if not path.is_relative_to(base.resolve()) or path.suffix != '.js':
            raise ValueError('invalid_boot_script')
        stat = path.stat()
        sources.append((str(path), stat.st_mtime_ns, stat.st_size))
    return _bundle(tuple(sources))


def style_sections(page: str) -> list[str]:
    # Lazy page styles are inserted at these exact cascade boundaries.
    return re.split(r'(?=<meta id="workspace-(?:page-style|polish)")', page)


@lru_cache(maxsize=32)
def _styles(sources: tuple, fonts: tuple | None) -> tuple[str, str] | None:
    parts = []
    for path, _, _ in sources:
        code = Path(path).read_text()
        if fonts:
            code = code.replace("@import url('/static/fonts/stitch-fonts.css');", Path(fonts[0]).read_text())
        # Unsupported future imports/relative URLs keep their original links.
        # Current shell sheets use only absolute asset and data URLs.
        if re.search(r'@import\s', code) or any(not url.strip(' \"\'').startswith(('/', 'data:', 'http:', 'https:', '#'))
                                               for url in re.findall(r'url\(([^)]+)\)', code)):
            return None
        parts.append(code)
    body = '\n'.join(parts)
    return body, sha256(body.encode()).hexdigest()[:20]


def style_bundles(root: Path) -> dict:
    sections = style_sections((root/'index.html').read_text())
    if len(sections) != 3:
        return {}
    font = root/'fonts'/'stitch-fonts.css'
    fonts = (str(font), font.stat().st_mtime_ns, font.stat().st_size) if font.is_file() else None
    result = {}
    for name, section in zip(STYLE_GROUPS, sections):
        sources = []
        for url in STYLE_LINK.findall(section):
            base = root if url.startswith('/static/') else vision_root(root)
            path = (base/url.split('/', 2)[2]).resolve()
            if not path.is_relative_to(base.resolve()) or path.suffix != '.css':
                raise ValueError('invalid_boot_style')
            stat = path.stat(); sources.append((str(path), stat.st_mtime_ns, stat.st_size))
        if sources:
            bundle = _styles(tuple(sources), fonts)
            if bundle:
                result[name] = bundle
    return result


@lru_cache(maxsize=32)
def _module_group_files(ml_path: str, mtime: int, size: int, group: str) -> tuple[str, ...]:
    text = Path(ml_path).read_text()
    match = re.search(rf'(?:\b|[\'"]){re.escape(group)}[\'"]?\s*:\s*\[([^\]]+)\]', text)
    if not match:
        return ()
    return tuple(item.strip().strip('\'"') for item in match.group(1).split(',') if item.strip())


def group_bundles(root: Path, group: str) -> dict[str, tuple[str, str]]:
    """Build immutable CSS/JS bundles for a named module-loader group."""
    if group not in MODULE_BUNDLE_GROUPS:
        return {}
    loader = root / 'module-loader.js'
    if not loader.is_file():
        return {}
    stat = loader.stat()
    names = _module_group_files(str(loader), stat.st_mtime_ns, stat.st_size, group)
    if not names:
        return {}
    root_resolved = root.resolve()
    css_sources, js_sources = [], []
    for rel in names:
        path = (root / rel).resolve()
        if not path.is_relative_to(root_resolved) or not path.is_file():
            return {}
        fstat = path.stat()
        entry = (str(path), fstat.st_mtime_ns, fstat.st_size)
        if path.suffix == '.css':
            css_sources.append(entry)
        elif path.suffix == '.js':
            js_sources.append(entry)
    result: dict[str, tuple[str, str]] = {}
    if css_sources:
        bundled_css = _styles(tuple(css_sources), None)
        if not bundled_css:
            return {}
        result['css'] = bundled_css
    if js_sources:
        result['js'] = _bundle(tuple(js_sources))
    return result


def render_index(root: Path) -> str:
    versions = {f.name: version(f) for f in root.iterdir() if f.suffix in {".js", ".css"}}
    terminal_dir = root / "terminal"
    if terminal_dir.is_dir():
        versions.update({f"terminal/{f.name}": version(f) for f in terminal_dir.iterdir() if f.suffix in {".js", ".css"}})
    versions.update({"/vision-assets/"+name: version(vision_root(root)/name)
                     for name in VISION_CODE if (vision_root(root)/name).is_file()})
    page = (root / "index.html").read_text()
    if DEFERRED.search(page):
        _, digest = boot_bundle(root)
        versions['workspace-boot.js'] = digest
        first = True
        def combine(match):
            nonlocal first
            if not first:
                return ''
            first = False
            return '<script defer="" src="'+BOOT_PATH+'"></script>'
        page = DEFERRED.sub(combine, page)
    sheets = style_bundles(root)
    sections = style_sections(page)
    for i, name in enumerate(STYLE_GROUPS):
        if name not in sheets:
            continue
        asset = f'workspace-{name}.css'
        versions[asset] = sheets[name][1]
        first = True
        def combine_style(match):
            nonlocal first
            if not first:
                return ''
            first = False
            return f'<link rel="stylesheet" href="/static/{asset}">'
        sections[i] = STYLE_LINK.sub(combine_style, sections[i])
    page = ''.join(sections)
    # These local scripts must run before the first stylesheet, without a
    # parser-blocking network round trip. Keep source files independently tested.
    for name in ("theme.js", "startup-hints.js"):
        source = root / name
        if source.is_file():
            code = re.sub(r"</script", r"<\\/script", source.read_text(), flags=re.I)
            page = page.replace(f'<script src="/static/{name}"></script>', f'<script>{code}</script>')
    def rewrite(match):
        prefix, name, end = match.groups()
        key = name if prefix.endswith('/static/') else '/vision-assets/'+name
        return f'{prefix}{name}?v={versions[key]}{end}' if key in versions else match[0]
    page = re.sub(r'((?:src|href)="/(?:static|vision-assets)/)([^"?]+)(?:\?[^"]*)?(")', rewrite, page)
    manifest_data: dict = dict(versions)
    group_map: dict[str, list[str]] = {}
    for group in MODULE_BUNDLE_GROUPS:
        gb = group_bundles(root, group)
        if 'css' in gb and 'js' in gb:
            css_name, js_name = f'workspace-{group}.css', f'workspace-{group}.js'
            manifest_data[css_name] = gb['css'][1]
            manifest_data[js_name] = gb['js'][1]
            group_map[group] = [css_name, js_name]
    if group_map:
        manifest_data['__bundles__'] = group_map
    manifest = json.dumps(manifest_data, separators=(",", ":")).replace("<", "\\u003c")
    return page.replace("<!-- asset-versions -->", f'<script type="application/json" id="asset-versions">{manifest}</script>')


def cache_policy(path: str, query_version: str | None, root: Path, status: int) -> str:
    if status not in {200, 206, 304}:
        return "no-store"
    if path == BOOT_PATH:
        return ("public, max-age=31536000, immutable" if query_version == boot_bundle(root)[1]
                else "private, no-cache")
    for name in STYLE_GROUPS:
        if path == f'/static/workspace-{name}.css':
            bundle = style_bundles(root).get(name)
            return ("public, max-age=31536000, immutable" if bundle and query_version == bundle[1]
                    else "private, no-cache")
    for group in MODULE_BUNDLE_GROUPS:
        if path == f'/static/workspace-{group}.css':
            bundle = group_bundles(root, group).get('css')
            return ("public, max-age=31536000, immutable" if bundle and query_version == bundle[1]
                    else "private, no-cache")
        if path == f'/static/workspace-{group}.js':
            bundle = group_bundles(root, group).get('js')
            return ("public, max-age=31536000, immutable" if bundle and query_version == bundle[1]
                    else "private, no-cache")
    if path.startswith("/static/"):
        relative = path.removeprefix("/static/")
    elif path.startswith("/coin-assets/"):
        relative, root = path.removeprefix("/coin-assets/"), coin_root(root)
        if Path(relative).suffix not in {".png", ".jpg", ".webp", ".gif"}:
            return "no-store"
    elif path.startswith("/vision-assets/") and path.removeprefix("/vision-assets/") in VISION_CODE:
        relative, root = path.removeprefix("/vision-assets/"), vision_root(root)
    else:
        return "no-store"
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()) or not candidate.is_file():
        return "no-store"
    if query_version and (candidate.suffix in {".js", ".css"} or path.startswith('/coin-assets/')) and query_version == version(candidate):
        return "public, max-age=31536000, immutable"
    return "private, no-cache"
