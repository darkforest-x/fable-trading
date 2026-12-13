"""Four authoritative documents, no fifth, and none of them pointing at nothing.

The consolidation's root cause was five repositories each maintaining a
HANDOFF.md that called itself the current truth. Merging them fixed the
repositories; nothing yet stops the same thing happening inside one repository,
where it looks like diligence rather than fragmentation.

So the division is written down in docs/DOC_MAP.md and checked here:

    HANDOFF.md          current truth        changes every round
    CLAUDE.md/AGENTS.md the iron rules       changes rarely
    ROADMAP.md          phases and gates     changes when a phase moves
    PROJECT_CHARTER.md  structure and flow   barely changes

The path check matters more than it looks. A charter that says "put X in
yoyo/contracts/" after that directory has been renamed is worse than no
charter: it is confidently wrong, and the reader has no way to tell which of
its claims still hold.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CHARTER = REPO / "docs" / "PROJECT_CHARTER.md"

AUTHORITATIVE = {
    "HANDOFF.md": "current truth",
    "CLAUDE.md": "iron rules",
    "AGENTS.md": "iron rules, kept identical to CLAUDE.md",
    "ROADMAP.md": "phases and gates",
    "docs/PROJECT_CHARTER.md": "structure and flow",
    "docs/DOC_MAP.md": "index",
}

#: Things that look like paths but are not: HTTP routes, placeholders, GitHub slugs, drive
#: letters, and the bulk archive, which lives in the main working tree rather
#: than in the worktree this suite may be running from.
NOT_A_PATH = re.compile(r"[<>*]|^https?:|^/api/|^[A-Z]:|^darkforest-x/|pXX|archive/consolidated")
RULES = REPO / "docs" / "rules"
STRATEGIES = REPO / "docs" / "strategies"
LINK = re.compile(r"\[[^\]\n]+\]\(([^)\n]+)\)")


def test_api_routes_are_distinct_from_repository_paths():
    assert NOT_A_PATH.search("/api/research/manual")
    for path in ("yoyo/research_workspace/api.py", "docs/api/manual.md", "/missing/path"):
        assert not NOT_A_PATH.search(path)


@pytest.mark.parametrize(("rel", "role"), sorted(AUTHORITATIVE.items()))
def test_each_authoritative_document_exists(rel: str, role: str):
    assert (REPO / rel).is_file(), f"{rel} is missing -- it holds {role}"


def test_the_iron_rules_are_identical_in_both_copies():
    """CLAUDE.md and AGENTS.md must not drift; two rule sets is no rule set.

    Everything below the title line, which scripts/hooks/pre-commit also
    ignores: the files are the same document under two names because Claude
    Code reads one and Codex the other, so only the heading may differ.
    """
    claude = (REPO / "CLAUDE.md").read_text(encoding="utf-8").split("\n", 1)[1]
    agents = (REPO / "AGENTS.md").read_text(encoding="utf-8").split("\n", 1)[1]
    assert claude == agents, (
        "CLAUDE.md and AGENTS.md have diverged. They are the same document under "
        "two names because different agents read different filenames; when they "
        "differ, whichever one you read is the wrong one."
    )


def test_the_charter_names_the_division_it_is_part_of():
    text = CHARTER.read_text(encoding="utf-8")
    for rel in ("HANDOFF.md", "CLAUDE.md", "ROADMAP.md"):
        assert rel in text, (
            f"the charter does not say what {rel} is for, so a reader cannot tell "
            "which document to put the next thing in"
        )


def test_every_path_the_charter_names_exists():
    """A charter with dead paths is confidently wrong, which is worse than silent."""
    text = CHARTER.read_text(encoding="utf-8")
    referenced = {
        match
        for match in re.findall(r"`([A-Za-z0-9_./-]+/[A-Za-z0-9_./-]*)`", text)
        if not NOT_A_PATH.search(match)
    }
    missing = sorted(
        rel for rel in referenced
        if not (REPO / rel).exists() and not (REPO / rel.rstrip("/")).exists()
    )
    assert not missing, (
        f"the charter names paths that do not exist: {missing}. Either the tree "
        "moved and the charter did not, or the charter describes an intention "
        "rather than the repository."
    )


def test_the_charter_defers_rather_than_restating_the_iron_rules():
    """Duplicated rules drift. The charter points; CLAUDE.md states.

    Checked by looking for the rule *numbers*: a charter that starts numbering
    iron rules has begun keeping a second copy of them.
    """
    text = CHARTER.read_text(encoding="utf-8")
    assert "CLAUDE.md" in text
    numbered = re.findall(r"铁律\s*\d+", text)
    assert not numbered, (
        f"the charter cites iron rules by number ({numbered}); numbers drift when "
        "CLAUDE.md is renumbered. Describe the constraint and point at CLAUDE.md."
    )


def test_no_fifth_document_claims_to_be_the_current_truth():
    """The failure mode that produced this consolidation, one directory down."""
    claimants = []
    for path in sorted(REPO.glob("*.md")) + sorted((REPO / "docs").glob("*.md")):
        rel = str(path.relative_to(REPO))
        if rel in AUTHORITATIVE:
            continue
        head = path.read_text(encoding="utf-8", errors="ignore")[:2000]
        if "当前真相" in head:
            claimants.append(rel)
    assert not claimants, (
        f"{claimants} declare 当前真相 in their opening. There is one, and it is at "
        "the top of HANDOFF.md."
    )


@pytest.mark.parametrize("name", ["AGENTS.md", "CLAUDE.md", "HANDOFF.md"])
def test_startup_documents_fit_their_utf8_budget(name):
    """Measure bytes, including the end of a Chinese-language document."""
    size = len((REPO / name).read_bytes())
    assert 0 < size <= 8192, f"{name}: {size} bytes. Move details to the relevant topic or archive."


def test_active_document_links_resolve_relative_to_each_document():
    paths = [REPO / name for name in AUTHORITATIVE]
    paths += [REPO / "docs/LEARNINGS_INDEX.md", REPO / "docs/ops/CODEX_DELEGATION.md"]
    paths += sorted(RULES.glob("*.md")) + sorted(STRATEGIES.rglob("*.md"))
    broken = []
    for path in paths:
        for link in LINK.findall(path.read_text(encoding="utf-8")):
            if link.startswith(("https://", "http://", "#")):
                continue
            target = (path.parent / link.split("#")[0]).resolve()
            if not target.is_relative_to(REPO) or not target.exists():
                broken.append((str(path.relative_to(REPO)), link))
    assert not broken, broken


def test_every_topic_and_strategy_is_reachable_from_the_entry_points():
    entry = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    index = (STRATEGIES / "INDEX.md").read_text(encoding="utf-8")
    routes = {url for row in entry.splitlines() if row.startswith("|") for url in LINK.findall(row)}
    assert "docs/strategies/INDEX.md" in routes
    for topic in RULES.glob("*.md"):
        assert topic.relative_to(REPO).as_posix() in routes
    for strategy in STRATEGIES.glob("*/README.md"):
        assert strategy.relative_to(STRATEGIES).as_posix() in LINK.findall(index)
    for account, folder in {
        "v3add20": "monday-fib", "live-allin3": "allin", "live-wick6x3mid": "wick",
        "live-breadth": "breadth", "live-cloud-v17": "cloud", "live-tl4h-b3": "trendline",
        "Playbook M1": "playbook-m1",
    }.items():
        rows = [s for s in index.splitlines() if s.startswith("|") and account in s.split("|")[1]]
        assert len(rows) == 1 and f"{folder}/README.md" in LINK.findall(rows[0]), account


@pytest.mark.parametrize(("task", "required"), [
    ("策略比较", {"research", "market-data"}),
    ("参数扫描", {"research", "backtesting", "market-data"}),
    ("模拟账户", {"paper-trading", "strategy", "INDEX"}),
    ("部署", {"live-trading", "engineering"}),
    ("合成图", {"machine-learning", "market-data", "ROADMAP"}),
    ("SpikeDesktop", {"desktop", "frontend"}),
    ("TradingView", {"pine", "frontend"}),
    ("外部交易资料", {"knowledge", "research"}),
])
def test_task_routes_include_the_required_reading(task, required):
    entry = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    row, = [s for s in entry.splitlines() if s.startswith("|") and task in s.split("|")[1]]
    assert required <= {Path(link).stem for link in LINK.findall(row)}


@pytest.mark.parametrize(("name", "markers"), [
    ("AGENTS.md", (
        "逐次明确授权", "禁止自动 promote", "P0/P1 通过前禁止新训练", "不建 worktree",
        "holdout 读取审批和消耗计数已取消", "禁止随机切分", "只跑模拟",
        'model="gpt-6-luna"', 'reasoning_effort="max"', "extract-approach", "不自动调用",
    )),
    ("ROADMAP.md", ("visible_end_at <= decision_at", "0.2%", "p < 0.01", "匹配随机对照", "100 笔")),
    ("docs/rules/research.md", ("匹配随机对照组", "同波动桶", "非方向性实验", "零假设对照")),
    ("docs/rules/backtesting.md", ("maker 0.02%", "taker 0.05%", "VectorBT", "NautilusTrader", "只跑一次")),
    ("docs/rules/market-data.md", ("Elements SE", "不做内容哈希", "不能创建同名空目录")),
    ("docs/rules/machine-learning.md", ("mirror_unconfirmed", "fliplr/flipud/mosaic/mixup/hsv", "事件谱系")),
    ("docs/rules/live-trading.md", ("max_signal_age_min", "FRESH_DETECT_MIN", "30min", "<15min", "detector=none")),
    ("docs/rules/engineering.md", ("pip install --dry-run", "constraints-ci.txt", "git add --dry-run", "0.109")),
    ("docs/rules/frontend.md", ("GEMINI_3_8_FLASH", "list_screens", "finally", "killall Chrome")),
    ("docs/rules/pine.md", ("豁免", "递增小版本", "私有 TradingView", "历史区域")),
    ("docs/rules/knowledge.md", ("唯一键", "未留笔记", "不自动创建 Markdown")),
    ("docs/rules/paper-trading.md", ("满仓未开", "每个渠道仍只发一条", "90秒", "不再推进倍投")),
    ("docs/strategies/monday-fib/README.md", ("含前视", "pending_score", "score_basis", "不改写")),
    ("docs/strategies/allin/README.md", ("track7060", "pre_touch", "1000U", "stakes")),
    ("docs/strategies/wick/README.md", ("track8060", "track9060", "track8160", "track9160", "track8260",
                                       "严格小于 1.5%", "0.6395668107499273")),
    ("docs/strategies/breadth/README.md", ("31–62", "30 分钟", "6 天", "影子行", "结果不明不重发")),
])
def test_high_risk_decisions_remain_in_their_assigned_documents(name, markers):
    """Flag deletions for review. A keyword check cannot validate the meaning of prose."""
    text = (REPO / name).read_text(encoding="utf-8")
    missing = [marker for marker in markers if marker not in text]
    assert not missing, (name, missing)
