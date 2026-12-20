# 界面与验收

## 网页与原生端

- 任何界面改动先由 Google Stitch 生成设计图和前端代码，再接入。用[官方 MCP](https://stitch.googleapis.com/mcp)，先确认可用和授权，生成、编辑、变体均指定 `modelId="GEMINI_3_8_FLASH"`。失败或额度不足说明阻塞，未经 Owner 当次豁免不跳过或换模型。
- 复用 [Spike 设计项目](https://stitch.withgoogle.com/projects/8978791379095391159)与规范页 `f98b0c7fc0ae4f9999ae9d078e649f48`。只给脱敏素材和占位数字，禁止上传账户、持仓、成交、凭据。保留页面 ID、设计图和代码出处。接真实只读数据，示例不可改变交易语义或权限。
- 生成后保存画板 ID 并直读。`list_screens` 和 `get_project.screenInstances` 可能同时漏项。超时先用已知画板核对，再查已登录网页的完整画布，取 ID 调 `get_screen` / `download_file`。空内框、列表未刷新不证明失败，不盲等、重发或申请豁免。
- 列表辅助操作优先用标题栏图标。触价排序保留评分、最新、最早。网页验收桌面和手机。
- [SpikeDesktop](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop) 区分 Core、Chart、Workspace 及 iOS 共享模块。保留个人设置，核对行情源、预热、缩放、收盘边界与回放游标。提醒、触区、确认、成交分开。改策略先查[档案](../strategies/INDEX.md)。

## macOS Spike 重大升级

Owner 已明确要求每次重大升级都在 Spike Notion 留详细版本说明。按[交易知识规范](research.md#交易知识)和对应项目版本键查重。Playbook 系列记在 [Mac M1–M4 项目](https://app.notion.com/p/4358856479af81a8911bc702728ae650)下，同一版本补充原页，新版本关联上一版。区分研究预览、本机安装、对外发布和实盘状态。

说明升级日期、范围、与上一版的差异、入口和操作示例、设置与旧版本兼容、验证证据、失败与已知限制、回退方式。涉及策略时注明决策时刻、样本区间、费用、对照、回撤和前向缺口。写后回读并给链接。小改动、普通回测和对外分发不在此项授权内。

## Pine / TradingView

Pine 指标持续豁免 Stitch。每次交付递增小版本，保留旧源码，另建版本文件和私有 TradingView 脚本，实际编译和看图验证。趋势线保留历史区域，局部减重叠、淡化旧线，不擅自全图限三条。

## 浏览器收尾

复用并记录本任务会话。成功、失败、中断均用 `finally` 或退出清理，只关已核实归属的临时标签页、会话及进程，Owner 指定保留的除外。禁用 `killall Chrome`、宽泛 pkill 或定时全局清理。保留日常会话与后台服务，核对临时进程退出、服务心跳与巡检计划。
