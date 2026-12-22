# V7 单指标全合一须独立隔离引擎、分离快/慢确认因果状态并保留旧偏好

- **问题**：将结构区间、纽约周一、云带、4H 阻支线和 M1–M4 收口为独立 V7 单指标时，容易把旧图例的眼睛隐藏态误删、让快确认与 2/2 摆点共用中轴离开状态引入轻微时序错位，或因历史/实时渲染标签过多导致与 HUD 和 FVG 撞字。
- **通用规则**：全合一版本仅通过新增可选开关在渲染层和图例层接管，绝不写坏用户原有云带/周一/趋势线偏好；同一候选体内若并存当根快确认（bar `i`）与滞后摆点确认（bar `i - 2`），各自维护独立的中轴离开状态；FVG、OB、MSB/Break、胶囊标签与 HUD 区域共用单一碰撞避让池，并在真实 K 线原生宿主渲染图上逐像素目视验收。

## 本次实现与验证依据

- 新增独立模块：[PlaybookV7Types.swift](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookV7Types.swift)、[PlaybookV7RangeEngine.swift](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookV7RangeEngine.swift)、[PlaybookV7ModelEngine.swift](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookV7ModelEngine.swift)、[DesktopCandleCanvas+PlaybookV7.swift](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Chart/DesktopCandleCanvas+PlaybookV7.swift) 与 [PlaybookV7Tests.swift](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/PlaybookV7Tests.swift)。
- 未改动 V3/V4/V6 核心引擎、盘中提醒引擎与模拟/实盘账本；`ChartOverlayConfig.v7Enabled` 采用可选解码保证旧工作区兼容。
- 实测踩坑：
  1. 在 [ChartIndicatorLegend.swift](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Chart/ChartIndicatorLegend.swift) 中若无条件返回 `false` 隐藏非激活状态的 `.playbookV7`，会导致用户点击“眼睛”隐藏后该行丢失（被 `ChartIndicatorLegendTests.testEyeKeepsRowAndRemoveDropsItUntilReenabled` 捕获），改为仅在回放或其他版本（V3/V4/V6）激活时过滤即可。
  2. 真实 ETH 1H 渲染图首轮暴露出右上角 HUD 遮挡右侧 `Mon +1.618` / `MSB` 以及 `12/14` 密集区多余 `triggerLabel` 叠字；改为精简主次胶囊、将 `MSB`/`FVG`/`OB` 全纳入统一 `placedRects` 并按 HUD 矩形左移右侧文字后，渲染清晰无重叠。
  3. 实机运行暴露两类后续问题并已彻底修复：① 非 BTC 币种带 BTC 基准在单根评估窗口（`r0 == r1`）会触发 `max(r0 + 1, 1)...r1` 闭区间崩溃，已加边界守卫并改用 `uniquingKeysWith:` 防止重复时间戳崩溃；② 未经历史实证的启发式 `G+E` 评分不应上屏或用于硬过滤（存在跨家族底分倒挂与共线重复加分），已全部撤回改用客观结构事实标签，并用跨家族因果层级去重（`M1 > M4-A/C > M2 > M4-B/D > M3`，同波 `M2` 合并为 `+TL`）、历史默认只留简洁骨架不铺大方块、收紧 `M4-B/D` 急跌/急拉前提与 `≥2.5%` 历史波幅门槛彻底解决糊屏问题。
  4. 实测 1200 根 ETH/BTC 1H 发现“无效区间多”源于 4 处耦合缺陷：历史/失效区间未在 `invalidatedAt` 停线导致平均 65–68h 僵尸拖尾、快拒绝 `0.25×ATR` 门槛放行仅回拉 `9%–19%` 箱高的贴边假拒绝、窄 `Sub` 子区间抢先确认清空大主区间种子、以及贴边连收 3 根小幅越界不判破位。改为失效即停线（仅对称 `±1.618` 回归期内保留对应延伸线）、快拒绝 `≥max(0.50×ATR, 22% span)` + 2/2 摆点 `≥15% span`、连续 3 根界外收盘破位、96 根种子过期及默认只画主区间（`≥2.8×ATR / ≥8 根 / ≥1.5%`）后，ETH 1H 区间从 13→8、BTC 1H 从 13→7 且视觉僵尸拖尾归零。
  5. 实测 87 天 ETH/BTC/SOL 共 75,000 根真实 5m K 线发现，依赖 `4×ATR` 暴冲起手的单腿造箱机制在小周期上既漏画真正横盘大箱体、又易被孤立长针绑架，且 1H 硬门槛（`1.5%`、`3.5%` M4 清算、`2.5%` 波幅、`36h` 回踩窗）不能直接跨周期套用。新增周期自适应「水平摆点箱体引擎（SwingBox）」作为 V7 默认算法（`5m` 用 `4/4` 摆点 `≥3.5×ATR & ≥0.60%`，`15m` 用 `3/3 ≥0.90%`，`1H` 用 `3/3 ≥1.80%`，要求水平对齐 `≤22%` 且形成期 `≥85%` 收盘落箱内），并按 $\sqrt{\Delta t}$ 缩放模型波幅与清算门槛，5m 极短命假区间率降 50%–74%、平均存活与覆盖率均翻倍，同时保留算法切换器与 `fixedH1OnLowerPeriods = false`。
- 验收：原生回归测试（`PlaybookV7Tests` 15/15、`PlaybookV6Tests` 9/9、`ChartIndicatorLegendTests` 5/5，共 29/29）0 失败通过；`SpikeDesktop` Release 构建与本地 `codesign --verify --deep --strict` 校验通过；真实 ETH 1H 与 5m 渲染快照分别保存于 `SpikeDesktop/build/V7Review/SPIKE-V7-ETH-1H.png` 与 `SPIKE-V7-ETH-5m.png`。仅验证了 macOS 图表端研究版，未做 iOS 同步、全市场回测或实盘准入。
