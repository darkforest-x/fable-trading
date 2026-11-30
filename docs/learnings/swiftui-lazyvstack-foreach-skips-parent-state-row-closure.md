# SwiftUI LazyVStack 内切换分支的 ForEach 闭包会跳过父视图 @State 刷新

- **问题**：在 `SignalSidebar` 的报警「触发记录 -> 全市场共振」列表中，点击「+63 更多」胶囊按钮没有任何反应，既不展开剩余币种也不变成「收起」。
- **死胡同**：
  1. 怀疑 `FlowTagLayout` 点击命中区域（hit-test）被遮挡或坐标偏移，但最小复现里直接构造在 `alarmSubTab = 2` 时点击能正常展开。
  2. 怀疑 Release 编译下 `SwiftUI.LazyState` 没调用 setter，反汇编确认点击回调确实执行了 `Set.insert` 和 `LazyState.wrappedValue.setter`。
  3. 怀疑 `LazyVStack` 懒加载导致父视图没订阅 `@State expandedAlarmBatches`，于是在 `triggerHistoryTabView` 顶部显式提前读取 `let expandedSnapshot = expandedAlarmBatches`——日志证明 `triggerHistoryTabView` 确实重算且打印了 `expanded=[52]`，但 `ForEach` 里面的行构建方法 `rowView(batch)` 依然完全没有被重新调用。
- **有效路径**：模拟用户真实路径（从 `alarmSubTab = 0` 切到 `2`，再从 `all` 切到 `spike`）后 100% 复现：`ScrollView` + `LazyVStack` 中存在 `if/else` 切换分支且 `ForEach` 数据源元素为 `Equatable`（`[SpikeAlertBatch]` 未变化）时，`LazyVStack` 会复用已缓存的行闭包而跳过重新调用父视图方法。将行方法拆成独立的子视图结构体 `MarketAlarmBatchRow: View`，让 `@State private var isExpanded` 归属在行结构体内部，点击后直接失效该行自身的 `body`，按钮数由 11 立刻展开到 74 并支持再次点击「收起」回到 11。
- **通用规则**：凡是 `LazyVStack` / `LazyHStack` 中带有行内交互展开/折叠状态的卡片，一律抽成独立 `View` 子结构体并在行内持有 `@State`（或传 `@Binding`），不要用父视图的 helper 方法闭包捕获父级 `@State Set<ID>`。
- **牵连**：`yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/SignalSidebar.swift`（`MarketAlarmBatchRow`）、`yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/FastTooltip.swift`（`FlowTagLayout`）、`SpikeDesktopTests.testMarketAlarmBatchExpandButtonRespondsToClick`。
