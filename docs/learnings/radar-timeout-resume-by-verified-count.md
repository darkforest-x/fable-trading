# 缩小复核批次时，按已校验的候选数续跑

- **问题**　分批后仍有单次调用触及 180 秒上限。首批超时回退到上次结果时，新快照也随之丢失。
- **死胡同**　原样重发同一批仍可能超时。把批次缩小后，如果用已完成批数乘新批长定位，会重复发送已经核验过的候选。
- **有效路径**　只记录 CLI 阶段，收到开始事件后将整次调用的时限放宽到 240 秒。独立保留中断的快照，手动续跑时将超时那批的实际条数减半，按已校验的候选数跳过原排序的前缀。
- **通用规则**　只在一批完整通过覆盖校验后推进位置。分别测试首批、中间批和不足一整批的末批超时，重新打开面板也不能自动重发。
- **牵连**　[进程](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/RadarReview.swift)、[快照](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/MarketRadarSession.swift)、[续跑用例](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/MarketRadarTests.swift)。
