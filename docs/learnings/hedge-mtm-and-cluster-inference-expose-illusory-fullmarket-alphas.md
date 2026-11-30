# 全市场多腿回测必须用聚类推断、同步联合 MTM 与精确时间戳契约防虚高

- **问题**：横跨 632/680 币 6 年全市场研究（Phase 1–4）中，传统单币回测习惯（i.i.d. 逐笔检验、分腿估算回撤、忽略资金费覆盖盲区与手写时间戳毫秒常数）在全市场并发与多空对冲场景下极易制造虚假显著性或口径漂移。
- **死胡同**：
  1. **仅看逐笔均值或 i.i.d. p 值筛选信号与过滤规则**：Phase 1 `L3` OOS 单日并发高达 59 笔，日聚类通过（`p=0.024`）但周聚类跨零（`p=0.090`）；Phase 3 `S1` 剔除周末/休市日在 OOS 相对同月随机删单虽 `p=0.023`，但日聚类 Bootstrap `p=0.247` 不显著且 MTM 回撤仍超 35%（`37.89%`）。
  2. **多空对冲误用单腿回撤相加、在平仓小时截断对冲收益或漏算多腿资金费**：对冲组合在同向市场暴跌时多空浮盈亏实时互抵（包括同小时换仓平仓的边界小时，绝不能逐腿 `min(0, b - pnl)` 清零盈利侧对冲），而只看已实现回撤又会掩盖多空脱钩逼空；极端资金费压测也必须保证单期均值与组合 MTM 曲线对多空双腿使用完全一致的费率参数；此外若对无历史资金费档案的币（如共享库中 `BTCUSDT` 资金费覆盖为 0 月）静默填 0，会系统性低估多头持仓成本。
  3. **手写时间戳毫秒常量与 pandas 3.x object 布尔取反陷阱**：共享 `lib_trendline.py` 中 `OOS_END_MS=1793232000000` 注释写为 `2026-10-28 00:00 UTC`，实为 `2026-10-29 00:00 UTC`（多出 1 天）；且 pandas 3.x 中 `merge` 后的可空布尔列直接 `~s.fillna(False)` 会按 `object` 位取反成 `-1/-2` 导致索引崩溃。
- **有效路径**：
  1. 所有全市场信号与时段过滤强制通过**配对日/周聚类 Bootstrap** + **同月同方向匹配随机等量删单对照**；
  2. 对冲与跨策略组合统一使用多腿联合 MTM 引擎（[phase4b_oos_nautilus_eval.py](../../experiments/active/exp-btc-regime-alt-dispersion-20261124-v1/phase4b_oos_nautilus_eval.py) `compute_hedge_mtm_dd`），在同一 1H/5m 时间网格上并行报告 `mtm_close_dd`、`mtm_comove_worst_dd`（同向暴涨/暴跌互抵）与 `mtm_decoupled_worst_dd`（全解耦下界），并按 5m 网格复核；无资金费覆盖时严格输出 `NaN` 不静默填 0；
  3. 用单测直接断言 `pd.to_datetime(...).dt.as_unit("ms").astype("int64")` 与配置常量逐毫秒相等，并对所有 merge 布尔列显式 `.astype("boolean").fillna(False).to_numpy(bool)`。
- **通用规则**：写全市场策略或跨策略组合脚本前，先把“聚类 Bootstrap + 多腿联合 MTM + 资金费覆盖守卫 + pandas 3.x 时间戳/布尔单测”当作最低基线，绝不拿 i.i.d. p 值、单腿已实现回撤或静默零填充资金费下结论。
- **牵连**：[test_phase3_us_open_clock.py](../../tests/test_phase3_us_open_clock.py)、[test_phase4_btc_regime_dispersion.py](../../tests/test_phase4_btc_regime_dispersion.py)、[lib_trendline.py](../../experiments/active/exp-trendline4h-fullmarket-20261124-shared/lib_trendline.py)、[phase4b_oos_nautilus_eval.py](../../experiments/active/exp-btc-regime-alt-dispersion-20261124-v1/phase4b_oos_nautilus_eval.py)。
