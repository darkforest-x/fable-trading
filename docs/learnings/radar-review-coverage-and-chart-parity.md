# 按已核验的批次恢复复核，让单币读图独立于全表扫描

- **问题**　163 个候选只等一个完整答复，超时后界面显示 0/163。固定条数的匿名图没有时间价格轴，无法从主图核实各周期的最后一根。
- **死胡同**　单纯延长超时不能保留已完成的工作。用实时价去核对历史快照，也会把未收盘的价格当成当时的证据。
- **有效路径**　本地排序后分批，逐批验证 ID 集合及提名资格。保留有效答复，手动续跑剩余批次。自选行独立预览，本地图与匿名图用同一组已收盘 K 线和 V3 锚点，仅本地显示绝对时间和价格。
- **通用规则**　区分未复核、暂缓与无候选。用中间批次超时、同一截止时刻的跨周期收线和表格行复用测试，分别验证覆盖、图表与点击目标。
- **牵连**　[会话](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/MarketRadarSession.swift)、[图表](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/RadarChartSheet.swift)、[单币入口测试](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/RadarDeepReviewTests.swift)。
