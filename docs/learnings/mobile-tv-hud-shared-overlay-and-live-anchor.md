# 移动端图表浮层与实时倒计时应挂载在双主图共有父容器并读取实时行与视口坐标

- **问题**：在 `#monday-reclaim-paper` 重构为 TradingView iOS 全屏沉浸移动端时，图表区同时存在「周一 1.618 区间主图（`.rp-chart-stage`）」与「嵌入 12H 云带主图（`#cloud-signal-wallpaper`）」两套主图容器；且实时 K 线收盘倒计时徽章在切换周期（如 1H → 15m）或收到实时 tick 后，与右侧价格轴现价标签发生 ~35px 垂直错位。
- **死胡同**：
  1. 若把移动端 HUD（图例、右上收起钮、左下撤销钮、收盘倒计时）放在 `.rp-chart-stage` 内，切到 `is-cloud-layout` 时 `.rp-chart-stage` 会被设为 `visibility: hidden`，导致云带模式下整套移动端 HUD 消失；
  2. `livePriceAnchor()` 最初从 `chart-drawings.js` 内部快照 `index.rows` 读取末根收盘价并直接用 `series.priceToCoordinate()` 作为 `fixed` 容器的 `top`，当实时 tick 仅更新 `instance.rows` 或画布距视口顶部存在安全区/顶条偏移时，倒计时徽章会漂移到现价上方。
- **有效路径**：
  1. 将移动端 HUD、底部双胶囊 Dock 与所有 Bottom Sheet 作为 `#monday-reclaim-paper` 直接子节点，并显式加入 `cloud-signals.css` 的 `#monday-reclaim-paper.is-cloud-layout > :not(...)` 可见白名单，使区间主图与云带主图天然共享同一套移动端壳；
  2. 利用 `chart-drawings.js` 同时挂载在区间主图与云带主图的特性，在 `livePriceAnchor()` 中优先读取实时更新的 `instance.rows` 末根收盘价，并叠加 `instance.canvas.getBoundingClientRect().top` 转换至视口坐标，确保倒计时徽章始终严丝合缝贴齐右侧现价标签正下方。
- **通用规则**：
  - 给同时支持区间/云带切换的图表工作台新增移动端悬浮 HUD 或底部抽屉时，先挂到 `#monday-reclaim-paper` 顶层并同步检查 `cloud-signals.css` 的 `:not(...)` 白名单；
  - 任何基于 Lightweight Charts `priceToCoordinate()` 的 DOM 叠层，都必须用实时 `instance.rows`（而非历史快照）并加上画布相对定位容器的 `rect.top` 偏移；
  - 覆盖历史移动端 CSS 时（尤其是 `touch-ledger.css`），务必核查旧规则是否使用了属性选择器（如 `[data-sidebar-view=signals]`）加 `display: grid` + `order`，否则新增图标会意外折行或左右颠倒。
- **牵连**：`yoyo/monitor/static/monday-reclaim-paper.js`、`yoyo/monitor/static/monday-reclaim-paper.css`、`yoyo/monitor/static/chart-drawings.js`、`yoyo/monitor/static/cloud-signals.css`、`yoyo/monitor/static/touch-ledger.css`
