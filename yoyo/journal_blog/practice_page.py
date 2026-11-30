"""Render the journal's process goals and the decisions that put them into practice."""
import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).parent
ASSETS = ROOT / "practice"


def _scenario(item: dict, opened: bool) -> str:
    text = {key: escape(value) for key, value in item.items()}
    source = ""
    if "source_url" in text:
        source = f'<a class="case-source" href="{text["source_url"]}">{text["source_label"]} ↗</a>'
    return f'''<details class="scenario glass" id="case-{text['id']}"{' open' if opened else ''}>
      <summary><span class="action-title">{text['title']}</span><small>{text['when']}</small><i aria-hidden="true"></i></summary>
      <div class="scenario-body"><div class="scenario-content">
        <div class="lesson">
          <div><h3>这次怎么练</h3><p>{text['action']}</p></div>
          <div><h3>为什么值得做</h3><p>{text['why']}</p></div>
        </div>
        <div class="criterion"><h3>怎样算做到</h3><p>{text['proof']}</p></div>
        {source}<div class="practice-tools" hidden><button type="button" class="record-practice" aria-haspopup="dialog"><i aria-hidden="true"></i>记一次练习</button>
        <button type="button" class="past-practice" aria-haspopup="dialog" hidden></button><span class="practice-receipt" role="status"></span></div>
      </div></div>
    </details>'''


def render_practice_page() -> str:
    chapters = json.loads((ASSETS / "scenarios.json").read_text(encoding="utf-8"))
    links, sections = [], []
    for number, chapter in enumerate(chapters, 1):
        stage = escape(chapter["id"])
        title = escape(chapter["title"])
        links.append(f'<li><a href="#stage-{stage}"><b>{number:02}</b>{title}</a></li>')
        scenarios = "".join(
            _scenario(item, number == 1 and index == 0)
            for index, item in enumerate(chapter["items"])
        )
        sections.append(f'''<section class="chapter" id="stage-{stage}" aria-labelledby="title-{stage}">
          <header class="chapter-head"><span class="chapter-number">{number:02}</span>{title}</header>
          <h2 id="title-{stage}">{escape(chapter["objective"])}</h2>
          <p class="chapter-intro"><b>小目标达成时</b> {escape(chapter["criterion"])}</p>
          <div class="scenarios">{scenarios}</div>
        </section>''')
    template = (ROOT / "action_timeline.html").read_text(encoding="utf-8")
    for key, value in {
        "STYLE": "\n".join((ASSETS / name).read_text(encoding="utf-8") for name in ("glass.css", "practice.css")),
        "INDEX": "".join(links),
        "CHAPTERS": "".join(sections),
        "SCRIPT": "\n".join((ASSETS / name).read_text(encoding="utf-8") for name in ("practice.js", "practice_checks.js")),
    }.items():
        template = template.replace("<!--" + key + "-->", value)
    return template


def build_practice_page(dist_dir: Path) -> None:
    folder = dist_dir / "timeline"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(render_practice_page(), encoding="utf-8")
