# 报警弹窗异步挂载图表必须按 alert.id 判陈旧，不能用对象引用判等

- **问题**：手机端全屏全局报警打开首页或切币后，K 线区长期纯黑空白，实测首次弹框甚至必须手动点「重新加载」才会出图。
- **死胡同**：起初以为只是 `dialog.showModal()` 晚于挂载、`document.hidden` 后台唤醒未重建，或 `catch` 静默吞错导致；修完这几处并加上明确加载提示后，真机首开仍然卡在「行情同步较慢，可点此重试」，手动点一次重试却瞬间出图。
- **有效路径**：对照实测追踪 `showDeskChart()` 中的异步守卫 `if (deskAlert !== a) return;`——全市场急跌爆发期每有新币触及，SSE 就会推送一份新的 JSON 快照并覆盖 `deskAlert` 为同 `id` 的新对象；任何一次 `await ensureChart()` / `await loadDisplay()` 期间只要来了一条 SSE 帧，引用判等立刻成立并提前中止挂载，还会把加载锁永久卡死。改为按 `deskAlert?.id !== alertId` 判陈旧、提前退出时释放加载锁，并把 `range-chart.css` 改为非阻塞加载后，首开 1 秒内自动出图。
- **通用规则**：凡是在 `await` 之后对 SSE/轮询驱动的当前对象做“是否已切换”守卫，一律对比稳定的业务主键（如 `id`、`symbol`、`period`）和单调递增请求序号，绝不用对象引用 `!==`；且所有提前 return 路径都必须维护 loading 状态不泄漏。
- **牵连**：`yoyo/monitor/static/spike-alarm.js`、`tests/monitor/frontend_spike_alarm.test.cjs`
