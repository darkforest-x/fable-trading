# OKX 未成交改单要绑定原单并验证回读

- **问题**：未成交限价单的入口价和附加止损、分档止盈都能被编辑，但 REST 回执只表示改单请求被接受；如果超时后重发，或只凭本地订单 ID 猜附加单身份，就可能重复修改或把不同交易所对象当成成功。
- **通用规则**：先用本地 `clOrdId` 读取原订单，核对持仓方向、数量、订单类型及已持久化的 OKX `ordId`。对附加保护改单，再从原单 `attachAlgoOrds` 唯一匹配 `attachAlgoClOrdId`，要求其 `attachAlgoId` 存在且不重复；按 OKX amend-order 契约带原 `px` 作为 `newPx`、明确 `pxAmendType=0`、`cxlOnFail=false`，拆分止盈保留 `sz`。只在再次读取同一个 `ordId` 后逐字段确认目标价格和全部附加档位才更新账本并返回成功。读回原价、读回字段不全或结果不一致时保留待核实标记，禁止盲重试；有部分成交时继续旧的 ManagedOrders 保护流程，不增加撤单。

适用范围是本地账本自管且仍未完成的 OKX 限价开仓单。OKX 官方 v5 参考：[Amend order / attachAlgoOrds](https://www.okx.com/docs-v5/en/)。离线回归使用临时 SQLite 账本和状态化 fake exchange，覆盖多空改价、附加 ID 校验、精确回读、超时、终态和部分成交；不触碰账户或交易服务。
