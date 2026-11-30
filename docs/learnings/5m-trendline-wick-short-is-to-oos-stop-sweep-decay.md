# 5m 插针 4H 趋势线做空：IS 6 年全正却在 OOS 崩于 2%–6% 止损档被密集扫损

- **问题**：基于全市场 638 个 Binance 永续合约（2020-03 至 2026-10-27）的 V1.9 4H 下降趋势线 5m 插针收回信号，经 IS（2020–2025H1）单变量迭代锁定的 3 套极简 3 规则空单方案（`前置急拉 + 1×ATR5m 抗扫针止损缓冲 + 2R 或回吐 50% 止盈`）在 IS 连续 6 个自然年全正（C1 净 `+0.315R`、PF `1.59`、超额 `p=0.017`），但一次性开箱封印 OOS（2025-07 至 2026-10-27）后三套全败（`-0.071R / +0.043R / -0.032R`，相对 1:2 等风险随机对照 `p = 0.71 ~ 0.99`）。
- **死胡同**：
  1. **IS 内多项直觉优化被直接证伪**：单靠上影占比（`uwr≥0.5`，`-0.085R`）或放量（`vol≥3x`，`-0.168R`）反而变差；挂限价单等反抽（`limit_retest35/50/at_line`，`+0.169R → -0.313R`）触发严重逆向选择——真瀑布单不给反抽机会，成交的恰恰是强多头二次破针单；触 1R 移保本（`BE@1R`）把净期望从 `+0.237R` 腰斩至 `+0.103R`。
  2. **以为 `1×ATR5m` 缓冲足以扛过 5m 扫针噪声**：在 IS 阶段确实把中位止损从 `1.54%` 拉宽到 `2.90%` 并救活了 2024 牛市，但 OOS 阶段微盘山寨微观流动性扫损进一步放大，IS 原先最赚钱的 `risk 2.0%–6.0%` 核心区间止损率从 `~50%` 暴涨至 `72.5%–76.2%`（C1 该两档均暴跌至 `-0.31R ~ -0.32R`）。
- **有效路径**：坚持先在 IS 单变量排雷、锁定 ≤3 套极简规则后**一次性封印 OOS 盲测**，并在 OOS 失败后按 `risk_pct` 止损距分桶尸检而非回头改参数重测；结果迅速暴露出 5m 针尖止损结构在 2025H2–2026 市场微结构下的本质脆弱性（延续了 1H 触线摸顶空单的失败教训，参见 [touch-bar-high-stops-underperform-random-entries.md](./touch-bar-high-stops-underperform-random-entries.md)）。
- **通用规则**：
  1. 研究“短周期插针阻力摸顶”策略时，切忌用 IS 多自然年全正替代近期微观结构（尤其是微盘高波动期）的独立 OOS 盲测，且必须按 `risk_pct` 分桶核对止损率迁移。
  2. 限价等反抽和早移 1R 保本在高弹性急拉空单中天然带逆向选择与洗盘损耗，不应作为默认增强项。
  3. 工程回测踩坑附注：NautilusTrader 批跑老币长周期需逐窗扫描精确 OHLC 小数位推算 `tick_size`（否则中途改 tickSize 会静默拒单 10%+）；`pandas 2.3` `pd.to_datetime` 默认微秒精度，转毫秒必须用 `.dt.as_unit("ms").astype("int64")` 而非 `// 10**6`。
- **牵连**：[stage5_oos_report.json](../../experiments/active/exp-trendline4h-5m-wick-short-20261124-v1/stage5_oos_report.json)、[nautilus_eval.py](../../experiments/active/exp-trendline4h-5m-wick-short-20261124-v1/nautilus_eval.py)、[trendline_break_rules.py](../../yoyo/monitor/trendline_break_rules.py)、[touch-bar-high-stops-underperform-random-entries.md](./touch-bar-high-stops-underperform-random-entries.md)。
