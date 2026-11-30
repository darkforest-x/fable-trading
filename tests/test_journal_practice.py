"""The timeline is a single, linkable field guide to decisions."""
import json
from html.parser import HTMLParser

from yoyo.journal_blog.practice_page import ASSETS, build_practice_page


class Guide(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.ids = []
        self.hrefs = []
        self.external_scripts = []

    def handle_data(self, data):
        self.text.append(data)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "a":
            self.hrefs.append(attrs["href"])
        if tag == "script" and "src" in attrs:
            self.external_scripts.append(attrs["src"])


def test_static_guide_preserves_chapters_and_scenario_deep_links(tmp_path):
    build_practice_page(tmp_path)
    page = (tmp_path / "timeline/index.html").read_text()
    guide = Guide()
    guide.feed(page)
    chapters = json.loads((ASSETS / "scenarios.json").read_text())
    assert len(chapters) == 7
    assert sum(len(c["items"]) for c in chapters) >= 40
    assert len(guide.ids) == len(set(guide.ids))
    assert all(href[1:] in guide.ids for href in guide.hrefs if href.startswith("#"))
    for chapter in chapters:
        assert chapter["objective"] in guide.text and chapter["criterion"] in "".join(guide.text)
        assert "#stage-" + chapter["id"] in guide.hrefs
        for scenario in chapter["items"]:
            assert "case-" + scenario["id"] in guide.ids
            assert all(scenario[key] in guide.text for key in ("title", "when", "why", "action", "proof"))
            assert f'<span class="action-title">{scenario["title"]}</span>' in page
    assert page.count('id="practice-sheet"') == 1
    assert page.count('class="record-practice"') == sum(len(c["items"]) for c in chapters)
    assert 'id="check-template"' not in page and 'class="cover-note"' not in page
    assert not guide.external_scripts
    assert all(name not in guide.ids for name in ("replay", "records", "focus-goal"))
    assert "".join(guide.text).count("我的目标不应该是赚钱，而是应该做正确的事") == 1
    assert "条件不到就空仓。亏后想重开，先找新依据。" not in page
