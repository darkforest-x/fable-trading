# 五分钟主图的 V3 计算时钟要查辅助数据

- **问题**　[Mac 图表](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/ChartTabState.swift)在 1、3、5 分钟主图优先给 V3 传入辅助 15 分钟数据，其次用 1 小时。图表周期本身无法证明确认和回踩都在五分钟发生。
- **通用规则**　按同一收盘时点分离主图、评估和回踩时钟。[并行观察器](../../yoyo/research_workspace/spike_goal/week_five.py)用原生引擎重建有辅助数据和直接五分钟两条路径。每周先从 288 根五分钟 K 核实纽约周一高低，再核对原始数据包、截短结果和历史辅助路径。[资金复算](../../yoyo/research_workspace/spike_goal/week_five_capital.py)只在真实经济条款一致时复用成交，保留当前优先级。

57 批历史、6 批截短检查、6,157 条辅助记录相符。最近半年的五分钟可执行候选 2,527 个，原辅助有 1,838 个，完全相同的来源和条款只有 20 个。五分钟账户 436 笔毛亏 243.55 U，手续费 144.22 U，滑点 138.30 U，资金费收入 1.24 U，净亏 524.83 U。未改桌面设置。
