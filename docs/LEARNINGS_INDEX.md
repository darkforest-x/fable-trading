# 经验检索

查[现行规则](../AGENTS.md)后，用这里的入口找踩过的坑和当时的证据。原文留在 [learnings/](learnings/)，保留原始路径与失败记录。没有单独的副本或需要手工更新的全量清单。

## 从仓库根查全文

```sh
python3 -m yoyo.cli.learnings live-allin3 评分
python3 -m yoyo.cli.learnings --topics
python3 -m yoyo.cli.learnings --topic research future --limit 5
python3 -m yoyo.cli.learnings --topic paper --limit 0
```

[检索工具](../yoyo/cli/learnings.py)只读本机 Markdown。多个词必须都出现，文件名与正文都参与匹配，不区分大小写。默认展示前 20 条，`--limit 0` 显示全部，`total` 为匹配笔记数。优先用实验 ID、账户名、实现文件名或中英文关键词找原文。

主题由标题和文件名自动匹配，一篇可归入多个主题，未匹配的归入 `other`。主题计数不能相加。未命中先去掉 `--topic` 全文检索，再查[实验登记](../experiments/registry.yaml)与[分析索引](../analysis/INDEX.md)。本地尚未提交的笔记也会被发现。

## 常用入口

| 主题 | 值得先看的案例 | 相关规则 |
|---|---|---|
| `research` | [对照与市场敞口](learnings/pool-internal-metrics-cannot-see-beta.md)、[窗口右端决定能否看见未来](learnings/window-length-does-not-control-future-visibility.md) | [研究](rules/research.md) |
| `backtest` | [原生成交与保证金核算要分别验证](learnings/native-fills-do-not-validate-a-margin-overlay.md) | [回测](rules/backtesting.md) |
| `strategy` | [K 线开盘时间与信号可见时间](learnings/bar-open-timestamps-must-not-be-labeled-as-signal-availability.md)、[手工复盘冻结原计划](learnings/manual-trade-journals-must-freeze-the-original-decision.md) | [策略](rules/strategy.md) |
| `data` | [发现数据集前检查移动盘](learnings/preflight-removable-storage-before-dataset-discovery.md) | [数据](rules/market-data.md) |
| `models` | [原始金标坐标](learnings/original-gold-geometry-beats-secondary-manual-reboxing.md)、[反例比例与金标保护](learnings/negative-ratio-must-not-weaken-gold-exclusion.md) | [模型](rules/machine-learning.md) |
| `paper` | [因果账户的评分与重放隔离](learnings/causal-paper-accounts-need-separate-score-and-replay-identities.md)、[通知中的评分和入场结果](learnings/touch-alerts-must-name-recorded-entry-outcomes.md) | [模拟](rules/paper-trading.md) |
| `ops` | [按管道时序推导新鲜度](learnings/freshness-gates-must-be-derived-from-pipeline-arithmetic.md) | [运行安全](rules/live-trading.md) |
| `client` | [核对 Stitch 画布加载](learnings/stitch-recovery-needs-a-loaded-canvas-not-a-navigation.md)、[Pine 升级与监控版本](learnings/pine-version-upgrades-do-not-upgrade-live-monitor-producers.md) | [界面](rules/frontend.md)、[Pine](rules/pine.md) |
| `engineering` | [入口截断如何漏掉末尾规则](learnings/project-instruction-budget-must-cover-the-tail.md) | [工程](rules/engineering.md) |

按[知识管理](rules/knowledge.md)留新笔记。表中只维护高频案例，新的笔记下次检索自动可见。
