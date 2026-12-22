# 回放时要按游标重算纽约日 TPO，裁掉右侧柱形仍可能泄漏后面的价格

- **问题**　当天新增一根半小时 K 线，既可能改变每格计数，也可能改变日内价格范围和全部 80 个格子的边界。把完整日轮廓截短，早先的控制点、价值区和单印区仍可能含有未来信息。行情缺一根时，重复交易的价格也可能被误标为单印。
- **通用规则**　先在同一合约和数据源内按收盘时刻截断，再划分交易日和价格格。回放后退时整份拒绝旧轮廓，等新数据重算。遇到缺口跳过该纽约日，也断开跨日迁移。用独立的逐价格区间求交核验计数，再在实际画布上检查平移、缩放和裁剪。

## 已撤回的图表试验

2026-12-23 按 Owner 要求移除三个图层、指标菜单入口与配套取数。本机恢复到加入 TPO 前的签名版本，六个共用文件与修改前的原件逐字节一致。保留[回测结论与复核方法](monday-breach-tpo-and-close-are-different-clocks.md)。以下为试验当时的实现记录，现行版本已无此入口。

## 试验版读图

在 macOS Spike 顶栏的指标菜单打开「TPO 市场轮廓 · 纽约日」。三项默认关闭，可独立叠加。青色横条按当天最高计数归一化，每个闭合 30 分钟块在高低覆盖的每格各记一次。琥珀色只标出两侧有重复交易价格的内部单印，排除极端尾部。紫色实线为控制点，虚线为 70% 价值区上下沿。形成中的控制点改用短断线。相邻两日价值区完全分离才记上移或下移，交叠或接触记重叠。POC 百分比单独比较两天的控制点。

同一张图可同时检查 FVG 和供需区。单印只描述价格在多少个半小时区间里出现，不度量成交量或停留分钟数。纽约自然日与[周一高点实验](monday-breach-tpo-and-close-are-different-clocks.md)的首次上破至结构确认窗口不同。观察层不改变模型、筛选、提醒或下单。

## 如何复核

把本机 `data/kline_fetched/okx_BTC_USDT_SWAP_5m_57699.csv` 的 57,699 根 K 线通过[原生计算](https://github.com/darkforest-x/fable-trading/blob/e1c04b52da133b561ae5fea88c9ef26ed79c6025/yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/SpikeTPOProfile.swift)聚合成 9,616 个完整半小时，按最后一根 5 分钟 K 线结束时间截止。按 UTC 半小时重采样并转纽约日，用[研究侧独立区间矩阵](../../yoyo/evaluation/m1d_break_tpo_audit.py)对照。201 个有数据的纽约日、16,080 格计数、571 个内部单印格、各日控制点及价值区边界一致。迁移为上移 27、下移 35、重叠 137、缺前日 2，起始残日不绘制。6 月 23 至 25 日分别有 15、5、5 个内部单印格。

[画布](https://github.com/darkforest-x/fable-trading/blob/e1c04b52da133b561ae5fea88c9ef26ed79c6025/yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Chart/TPOChartOverlay.swift)的[原生渲染测试](https://github.com/darkforest-x/fable-trading/blob/e1c04b52da133b561ae5fea88c9ef26ed79c6025/yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/SpikeTPOOverlayTests.swift)逐帧检查各层和叠加后的像素列、六档缩放、对数价格轴、越界裁剪、回退和数据断档。设计参考来自 [Spike Stitch 项目](https://stitch.withgoogle.com/projects/8978791379095391159)，规范页 `f98b0c7fc0ae4f9999ae9d078e649f48`，生成模型 `GEMINI_3_8_FLASH`，画板 `5922770710de459abc2d2dcbb7fe2e04`，设计图 `84ef0a701e984914b1fe683d174ea8bc`，前端代码 `ee173b702c714a69a5fc5261d4003296`。主图和行情接入均用原生实现。

## 试验时的本机接入与回退

30 分钟及以下直接用图表数据，更小周期须完整覆盖半小时。高周期另取当前合约的 OKX 30 分钟行情，最多覆盖视窗末端约一年。历史接口按开盘时刻包含端点，最后请求时刻取截止前最后一个完整块的开盘。窗口额外预热前一纽约日，按完整日向右取整再受回放游标限制。缺页保留已有的有效日，不递归触发请求。策略回放缺少同源半小时数据时提示切换周期。实际在线补页的耗时取决于网络。

2026-12-23 在原生 MainTerminalView 中用 BTC 实际行情回放，先后检查三层叠加、图例隐藏恢复、回退和单独显示单印。首轮最左日标签和图例重叠，改为优先避让图例并复查。图表、设置、历史跳转和回放共 33 项测试通过。单独以 main 的 Candle、ChartCoordinateMapper 和主题定义编译可独立提交的原生组件，相关 17 项测试通过，与 33 项有重叠。截图和补丁在本机 SpikeDesktop/build/TPOReview。BTC-TPO.png 的 SHA-256 为 `c097db2aa24669d1271b6226f02ae0e74e9a8e85be91b9b5c70c74cf4788134b`。

本机图例、历史窗口和 V7 等已有改动尚未提交。只提交独立计算、绘制、菜单组件和对应测试。与这些本机改动耦合的接线与集成测试保留在工作区。相对于本轮开始前本机源码的完整增量为 `build/TPOReview/Spike-TPO.patch`，SHA-256 为 `7af9d63a5aeae1a2dc6696ce1e876b111341a069705117342f409e39d78caf20`，已用 `git apply --reverse --check` 验证。补丁已含单独提交的组件，只适用本轮前的对应工作区。签名校验通过的本机 Release 可执行文件 SHA-256 为 `f38c48b810cbcce3425716c62573ad1ed0a571f72f412ee6f3a94a3963922cc9`。可以关闭三层，或在退出应用后从本机 `build/Backups/SPIKE-pre-tpo-20261223-000905.zip` 恢复上一版。
