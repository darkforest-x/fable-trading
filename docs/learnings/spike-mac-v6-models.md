# V6 主图恢复原生模型标注，区间和识别共用同一个来源

- **问题**　[前一次区间修复](spike-mac-v6-ranges.md)接入了参考线，却叠加两套价格和新文字。用于双来源摘要的快照只描述雷达与回测条数，标注数组为空。BTC 1H 主图因此漏掉原本已识别的 M3-B。只看历史报价圆点和价格线会误判为修复成功。
- **通用规则**　先对比相同设置下原生引擎输出、主图输入、实际渲染三处。图表取同一来源的全部标注、样式、评分和雷达，历史模拟点独立开关。用同一组真实 K 线逐项比较标注与价格区间，并对比渲染图。模型名、结构突破、区块、箭头、价格轴和形态失效状态都要核对。没有当前有效模型时，不能用历史形态充当当前提示。

默认使用 V4.2 结构模型。指标菜单可切到 V3 日历模型。两者沿用各自显示设置和原生绘制，设置面板注明共用关系。仅在选择历史模拟时叠加报价标记。原生形态与历史获资不等价，V6 不带出原计划动作及来源历史胜率，不改信号规则、档位、费用或资金回执。

本机 OKX BTC-USDT-SWAP，截止 2026-12-20 16:00 UTC。14400 根五分钟聚合出 4800 根十五分钟及 1200 根小时，全部小时 OHLC 与原生一致。单边复测下结构为 43651.9 至 46150.0。结构源有三条标注，图中可见 12 月 16 日 M3-B 60 分。原 V6 输入为空，修复后与三条原始记录逐项相等。日历另有 17 条标注，不能叠加计算为出资。V4 和 V6 同样关闭云带及月首周，2940×1654 原生渲染图在横向 4.3% 至 95.7%、纵向 20% 至 91% 的区域逐像素比较，改前相差 84742 像素，改后为 0。版本按钮、图例文字和时钟不作相同比较。四组原生测试共 38 项通过。测试宿主使用 MainTerminalView，未接管正在运行的窗口。

[渲染入口](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/MainTerminalView.swift)、[快照](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV6Engine.swift)和[回归测试](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/PlaybookV6Tests.swift)依赖本机其他未提交改动。增量补丁保留在 SpikeDesktop/build/V6Review/Spike-V6-models.patch，SHA-256 `0396d96d6aa64436441372ac82f239ed8d6524d66ed1ff28786e7fe035c308cb`。修复后原生截图 SPIKE-BTC-V6.png，SHA-256 `2a2639339fbf89c8168ac6f2fe607b01af1577167626a15deb63a886a2c28ec3`。本机安装包二进制 `0cf660a9f26297547e1948b4ebda7a07421c243769f6444aace6a951c70e0d43`。已更正同版本 [Notion 说明](https://app.notion.com/p/43c8856479af81a19b78e92b9bd938c3)。
