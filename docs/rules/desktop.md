# SpikeDesktop 与原生客户端

原生 macOS 入口在 [SpikeDesktop](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop)，工程为同级 `SpikeDesktop.xcodeproj`。iOS 位于 `yoyo/discipline_app/native/SpikeDiscipline`，共用模块在 `SpikeShared`。先辨别变动影响的平台。

- 布局、交互、颜色、字体、图表样式等改动先执行[界面流程](frontend.md)。只有 TradingView 的 Pine 指标享受对应豁免。保留用户工作区和持久化设置，不用真实账户数据作设计素材。
- `Core/` 管行情、模型、提醒和设置语义，`Chart/` 管绘制与输入，`Workspace/` 管视图与回放。区分渲染、检测、触发提醒和成交。核对数据源、标的、时间周期、收盘边界、指标预热和缩放；回放不能看到游标后的行情。
- 变更交易语义时查[策略档案](../strategies/INDEX.md)和对应服务端实现。特别区分 `PlaybookModelV3Engine.swift` 的区域触及与研究中收盘确认的入场。只改展示时不连带更换算法或账户。
- 验证受影响的目标和实际交互，说明未覆盖环境。涉及网页时做桌面及手机验收，按界面规范清理临时浏览器。
