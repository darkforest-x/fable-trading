# 复盘图可直接使用 SpikeDesktop 的原生画布

- **问题**　同一条 M1-A 的价格和时间都相符，双面板图仍难以和看盘界面对照。只把 K 线改成蓝绿色还会丢失周一着色、标注避让、需求区和回踩影线的相对位置。
- **通用规则**　先用同一币种、同一纽约周和相同截止时点核对原生标注，再用桌面画布离屏导出。分别验证首个可执行信号与历史图回踩。行情和评分一致后再看视窗、字号、图标和价格轴是否可读。

[导出入口](../../yoyo/research_workspace/spike_goal/m1a_macos_export.py)读取原始制图索引，按记录的数据源恢复五天预热和当周 15 分钟 K 线。[离线程序](../../yoyo/research_workspace/spike_goal/radar/macos/main.swift)用事件扫低时间选中周末快照里的目标波次。峰值处的反向观察只取画面最后一根收盘时已出现的标注。峰值相对历史图确认价的变化与首次信号回测净值分别保留在原索引中。

临时编译时去掉 AppKit 事件桥和程序入口，保留 SwiftUI 图层。使用独立目录放置币种图标，避免离屏时显示字母占位。跨多日的图保留每根至少 2.4 点的间距，低于 2.2 点时桌面端会隐藏文字。用 PEPE 检查相邻小数刻度能否区分，用最长的 AVAX 案例检查两端是否留有标注空间。导出专用改动只存在于临时模块内。

在 macOS 仓库根目录使用空输出目录。可加 `--match 2026-04-06_ETH` 单独检查一张。

```sh
build_dir=$(mktemp -d)
.venv/bin/python -m yoyo.research_workspace.spike_goal.m1a_macos_build "$build_dir"
.venv/bin/python -m yoyo.research_workspace.spike_goal.m1a_macos_export \
  --exe "$build_dir/export" --out "$build_dir/charts"
```
