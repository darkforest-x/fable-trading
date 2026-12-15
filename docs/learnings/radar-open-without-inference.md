# 把打开面板、启动复核和选择图表周期分开

- **问题**　点开面板会自动开始有额度成本的复核。纽约周一区间未定型时，点币还会将主图切到结构来源的 12H。扫描中的酝酿项会挤满列表。
- **死胡同**　限制送审条数会丢失候选，限制列表长度也无法解决打开即扣额度、切币改变看图周期的问题。
- **有效路径**　手动模式默认只切换可见性。持久化的自动开关只在下次打开时生效。优先项直接展示，其他分组折叠，已触发的保留为回看。主操作沿用自选的切币行为，只有明确点击来源周期才切周期。
- **通用规则**　测试分别验证模型调用的触发条件、全量候选与展示分组守恒、观察周期与当前周期不同的点击结果。取消已提交的请求不能保证返还额度。
- **牵连**　[扫描会话](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/MarketRadarSession.swift)、[面板](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/MarketRadarPanel.swift)、[覆盖测试](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/MarketRadarTests.swift)。
