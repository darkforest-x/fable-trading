# 工程

- 新 Python 实现放 `yoyo/`，`src/` 只转发。四层禁止互相 import，只经 `yoyo/contracts/` 和 `yoyo/data/`。模块 docstring 交代来源与决策依据。相同语义结果不一致时量化、登记，交 Owner 裁决。保留 [ATR 播种差异](../consolidation/DUPLICATE_SEMANTICS.md)第 4 节的 0.109。
- Mac 做数据、评估和决策，获准训练用 3060。torch、ultralytics、numpy、pandas 与 CI 的 `constraints-ci.txt` 同版本。`scripts/train_on_3060.sh` 拒绝版本不符。新库先 `pip install --dry-run --report -`，cleanlab、aeon 等按 `requirements-eval.txt` 独立安装。
- 在仓库根运行 `.venv/bin/python -m pytest` 及相关用例。CI 从 `requirements.txt` 安装并锁版本。本仓导入不得依赖兄弟仓。保留 boundaries、causality、parity 和登记检查。四仓回迁验哈希与历史分界一致性测试仍有效，[外盘迁移](market-data.md)另按其规定。失败先查因，不绕过。
- 验收忽略规则用 `git status --short -uall` 和 `git add --dry-run -A <dir> | wc -l`。目录级忽略会令子项否定规则失效。保留他人改动，不覆盖历史报告、经验或旧路径。
- [AGENTS.md](../../AGENTS.md) 与 [CLAUDE.md](../../CLAUDE.md) 除首行外相同。入口与交接各不超过 8 KiB，改后跑 `tests/boundaries/test_authoritative_docs.py`。新克隆用 `git config core.hooksPath scripts/hooks` 启用同步检查。
