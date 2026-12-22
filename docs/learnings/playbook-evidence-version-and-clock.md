# 从 Playbook 追溯回测时，要核对成交版本和对照时钟

- **问题**　同一张卡片可能引用其他退出方式的回撤。同一笔成交也会先后出现在 Gemini 图集、独立信号表和组合账本。单查实验名称，既容易漏掉早期研究，也可能把一次回放算成多次验证。
- **通用规则**　先按手册、策略卡、原生提醒分别取规则，再按市场与期间、边界、首次可见时间、入场订单类型、退出、费用和资金约束定位原始行。用同币、方向、事件及报价时间查重。分列全部机会、独立成交、资金单、可配对样本与资金费齐全的配对组。缺少同版结果时保留缺口。

## 可反查的本机线索

部分原件仅在本机。可在 Gemini Antigravity 的 `brain` 下按文件名查找，再从本机 `web/playbook-app/src/data/quantStrategies.ts` 和 `experiments/active/` 核对。以下线索不要求将私人会话或本机文件上传。

| 入口 | 原件与判别方法 |
|---|---|
| M1 的 S1、S2、S3 | 从 `phase_a_m1_backtest_report.md`、`phase_a_v2_refinement_report.md` 查到 `exp-playbook-m1-retest-refinement-20261206-v2`。对照 `booklet_m1_ledgers.json.gz`、`results_v2_632_5m.parquet` 和 `portfolio_mtm_audit_v2.csv`。S1 的 12.41% 压力回撤用 T2 分腿，卡片用 T1 中轴。S2 的 817.83 U 用 R15m / T2，卡片用 L1 / T3。S3 普通 R15m / T3 的逐笔入场均收 taker 费，Deep 另计。|
| M2-A 与 R2 | `m2a_r2_trade_gallery.md` 指向 `exp-trendline4h-break-retest-20261202-v1`。先核对回踩、蓄势和再突破，再查[支撑线可见时间](radar-r2-support-visible-matches.md)与[共同持有窗](rebreak-exit-fixed-horizon.md)。|
| 趋势线 L3 与 S1 | `combo_L3c1h_S1tp5r_3x3_review.md` 对应 `exp-trendline4h-reclaim-matrix-20261123-v1` 的三槽账本。其 S1 是 5R 回收空头，和 M1 策略卡 S1 同名。核对模拟账户时还要检查槽位数和每笔风险。|
| V7 | 从 `v7_trading_guide.md` 追到 `exp_v7_audit_5m.py`。原混合边界共用等待状态。[拆开位置](spike-v7-position-premium.md)与[拆开确认阶段](spike-monday-stage-wait.md)各有自己的分母，行情重叠。|

## 对照也要检查策略能否在当时触发

在[原始路径](../../experiments/active/exp-spike-playbook-paths-okx26-20261221-v1/okx26-playbook-paths.json.gz)的 `rows` 中取 `arm=monday`、`stage=break`、`side=1`，保留 `labels` 长度为 3 的行。将 `clocks` 的毫秒时间转为 `America/New_York`，首项为信号，后两项为对照。738 个信号分布在 52 个纽约周，352 个在周二。1,476 个对照中 196 个在周二、222 个在周一，195 个与各自信号同星期几。

[原研究](spike-mac-v6-m3-entries.md)比较了突破与一般随机时点的 24 小时净收益，匹配了时段、分钟和波动。若要判断纽约周一高点本身的贡献，还需比较相同交易日、相近行情中其他已知高点的突破，保留未配对机会。星期分布差异本身不能说明收益来自哪一项。
