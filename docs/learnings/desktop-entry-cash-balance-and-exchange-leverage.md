# 用现金余额限仓时，要分清下单倍数、计入额度的金额和交易所杠杆

- **问题**：照搬手机的剩余额度滑杆会把所有山寨币合并到同一池，并把含浮盈亏的权益当作余额。直接向交易所传 10 或 5 又会改变保证金设置，无法约束全账户合计名义仓位。
- **通用规则**：先用现金余额、权益和可用保证金三个不同的值做测试。核对用户输入、预览和最终交易指令各自的单位，另用已经占用大部分总额度的账户，检查单币和总额中剩余较少的一项是否生效。

在 [Mac 下单面板](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/DesktopOrderPanel.swift) 中，本次倍数表示新增额度，按 OKX USDT 的 `cashBal` 计算。BTC、ETH 各 10 倍，其他币各 5 倍，全账户 37 倍。单笔计划风险继续以净值为基准，保证金另受可用资金约束。已有仓位按方向累加，开仓挂单预占未成交部分，明确的减仓委托不占新开额度。交易所杠杆由[原服务](../../yoyo/discipline_app/live_book.py)按共享杠杆与合约档位确定。

例如余额 1,000 U，某山寨币已用 1,100 U，全账户已用 36,500 U。该币剩余 3,900 U，全账户只剩 500 U，申请上限是 0.5 倍。手续费预留、合约步长、止损风险和保证金可能进一步缩小可成交量。预览应同时看名义金额和计入额度的金额，限价低于当前价时两者可能不同。提交前重新核对账户，价格与余额随后仍会变化，额度检查本身不会强制减仓。

[客户端协议](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/DesktopOrderService.swift)使用显式桌面字段并要求服务返回对应币种和计算口径。旧服务即使能连通也不能据此开放提交。先保存请求编号，确认超时只核对同一个编号，不能用新编号重发。用 [Mac 单测](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/DesktopOrderTests.swift) 验证旧服务、换账户、重复点击、重启恢复和临界小数。原生交互复核可在仓库根运行 `PYTHONPATH=. .venv/bin/python tests/discipline_app/serve_accounts_ui_fixture.py`，独立 Debug 构建设置 `SPIKE_ORDER_FIXTURE=1`。面板须显示「模拟」，仅连接本机 8916 的测试账本。

[Stitch 项目](https://stitch.withgoogle.com/projects/8978791379095391159)的规范页为 `f98b0c7fc0ae4f9999ae9d078e649f48`，模型为 `GEMINI_3_8_FLASH`。生成连接超时后在完整画布找到[下单画板](https://stitch.withgoogle.com/projects/8978791379095391159?node-id=76c88003395d4f7cb9b4ad2968470180)，直读设计图 `02107d68719e4cfba0915be19b2faff3` 与前端代码 `de156a03465c4503ac3cbc2010d9975a`。本机原稿存于 `SpikeDesktop/build/EntryQA/design/`。
