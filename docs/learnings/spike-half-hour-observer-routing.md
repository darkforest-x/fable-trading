# 三十分钟图的周一区间与固定小时结构需要分开核对回踩输入

- **问题**　第一版观察器把辅助 15 分钟收盘同时传给 V3 和 V4.2。[Mac 图表入口](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/ChartTabState.swift)中 V3 确实接收它，但结构图只有母区间周期等于图表周期且满足回踩条件时才接收。固定 1H 区间的 30 分钟 V4.2 不能直接引用本次带辅助输入的成绩。
- **通用规则**　逐项核对原生调用方和计算内核。短周期先按 UTC 对齐合成完整 K 线，再核验辅助序列的实际开关和最新可用边界。保存偏离入口的实验作单因素对照，独立复现正确路由并检验未受影响分支逐单一致。

[辅助观察器](../../yoyo/research_workspace/spike_goal/chart_half.py)覆盖 469,247 个标的收盘时刻和 14 批截短核对。[资金复盘](../../yoyo/research_workspace/spike_goal/chart_half_capital.py)中 V3 前一半年、主窗口、最近半年期末为 617.65、516.42、530.77 U，最近配对为 536.17 U，对照 603.32、420.31 U。带辅助输入的双边期末为 1,092.17、911.09、906.80 U。
