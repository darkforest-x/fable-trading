# 嵌入式信号壁纸必须同步保留 `body.reclaim-ledger-open` 以避免右侧栏遮挡价格轴

- **问题**：主工作区切换至「信号」布局（`.is-cloud-layout`）且右侧栏保持展开时，信号主图最右侧 308px 区域（含最新 K 线和 Y 轴价格刻度）被右侧交易簿抽屉严实遮挡。
- **死胡同**：先怀疑 `cloud-signals.css` 给 `#cloud-signal-wallpaper` 写了 `right: 0` 或是 CSS 特异性/加载顺序盖过了 `touch-ledger.css`；但排查发现 `touch-ledger.css` 已定义了高特异性的 `body.reclaim-ledger-open #monday-reclaim-paper.has-ledger.is-cloud-layout #cloud-signal-wallpaper { right: var(--rp-sidebar-width, 308px); }`。
- **有效路径**：根因在 `monday-reclaim-paper.js` 的 `syncBodyLedger()` 函数仍残留历史判断 `&& !cloudLayout`——进入信号模式后主动移除了 `body.reclaim-ledger-open`，导致所有联动右栏宽度的布局样式与绘图浮条居中公式一起失效。删掉 `&& !cloudLayout` 后，两个视觉模式同步共享同一套侧栏宽度状态机。
- **通用规则**：当嵌入式绝对定位画布（如壁纸容器）的 CSS 已明确根据 `body` 状态类做让位，而真实表现仍被遮挡时，优先核对运行时 JS 是否还在某个子模式入口顺手把该 `body` 状态类清掉了，而不是堆叠更多 `!important` CSS 覆盖。
- **牵连**：`yoyo/monitor/static/monday-reclaim-paper.js`、`yoyo/monitor/static/touch-ledger.css`、`yoyo/monitor/static/cloud-signals.css`、`tests/monitor/frontend_cloud_sidebar.test.cjs`。
