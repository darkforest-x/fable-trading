# V6 可以叠加纽约周一参考线，模型仍按所选来源识别

- **问题**　V6 默认跟随 V4.2 结构模式，周一高低线和着色此前被绑定在日历来源上。切换至 V3 可以看到周一，但会一起切换模型。旧手机端只有两种版本可选。
- **通用规则**　将区间及识别来源、周一显示和历史模拟点分开。用同一批 K 线对照开关前后的区间、标注和价格轴，再验证切换版本、关云带、日历来源、横竖屏与旧设置恢复。周一颜色随纽约当地时间，最终区间须到周一结束且数据已就绪才能出现。

Mac 的「指标与脚本」和 iPhone 的「指标设置」在 V6 结构模式提供「周一 K 线着色与区间」，各端独立保存，默认关闭。Mac 让当前和历史蜡烛、价格标、周区间共用开关，单独刷新自定义蜡烛缓存，不写回原色板。手机在 V4.2 右侧提供 V6.0，旧偏好仍能解码。两端沿用原始 V3 或 V4.2 识别，调用相同的 [V6 观察层](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV6Engine.swift)。手机使用其原生图表绘制，未承诺跨端像素或不同预热数据下的所有信号相同。

本机 2026-12-21 验证

- [Mac 测试](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/PlaybookV6Tests.swift)等 39 项通过。BTC 1H 结构 43,651.9–46,150.0 和历史 M3-B 保留。打开后有周一 44,428.8–47,641.6、绿色 K 线及 1.618。Mac 通用签名包原位更新，未关闭使用中的窗口。
- [手机引擎](../../yoyo/discipline_app/native/SpikePocket/Tests/EngineTests.swift)等 72 项通过。[横竖屏交互](../../yoyo/discipline_app/native/SpikePocket/UITests/ViewerInteractionTests.swift)在 iPhone Air 模拟器通过。将原有 ETH-1H-range.json 和 ETH-15m-range.json 分别复制到测试应用 Library/Caches 的 UITest-ETH-USDT-SWAP-1H.json 和 UITest-ETH-USDT-SWAP-15m.json，使用 SpikePocketUI 的 testV6MondayAndRecognition。仅 Debug 模拟器接受这组离线测试参数。ETH 1H 显示 1,365.00–1,489.94。前两次交互测试有开关未切换，保留 ui、touch 失败记录，按控件中心触发并等待状态的 verify 通过。真机更新至 Spike 1.0 Build 8，回读安装版本，未在真机操作界面。
- 图表及文档约束 49 项通过。用 mac_v6_chart 重新生成 26 币 410 条候选、122 笔模拟出资，两端安装包与生成文件 SHA-256 均为 `bc23bdd8e8beac351c592da4145b836318b39d5d1ed4c67aefafb842d5437ff2`。这是历史记录文件的校验，未改变账户和策略，也不能证明实盘可成交性。

手机设计来自 [Stitch](https://stitch.withgoogle.com/projects/8978791379095391159) 画板 `e6478288068248f18afb1fb462e42566`，截图 `f165d6ff506f42729caafe337bd7f114`，前端代码 `3cb3f373c1464865a82852ff408dd696`。生成请求曾断开，按已生成画板读取，无需重发。截图、HTML、测试日志和补丁保留在 SpikeDesktop/build/V6Review/weekday。两端已有其他未提交源码，按修改前快照仅提取本次增量 `Spike-V6-monday-pocket.patch`，SHA-256 为 `321a364574e404764a8efef8c712f8a5983bcdb5409427982cca5bacaa18096e`，已反向检查可应用。依赖原工作区，不可直接用于干净克隆。版本差异、四张图和回退方法已补入[原版本页](https://app.notion.com/p/43c8856479af81a19b78e92b9bd938c3)。
