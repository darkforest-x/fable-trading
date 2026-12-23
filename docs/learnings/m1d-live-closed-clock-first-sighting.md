# 分清行情缺测与收盘时首次可见的零信号

- **问题**　交易所刚过整点或一刻钟，有些接口尚未返回带确认标志的最后一根 5 分钟 K 线。若直接做二维索引，空数组会提前中断整组观测。
- **通用规则**　只读确认收盘。空响应只能在原期限内重试。超期或程序退出保留为缺测，不能填成零或补记旧信号。下次观测必须事先锁定时点，以前一根的截断输入核对收盘前的原始输入。先完成一次性落盘，再允许读取延迟报价。

2026 年 12 月 23 日 06:45 UTC 首次采集因空数组索引退出。[失败记录](../../experiments/active/exp-spike-m1d-first-seen-okx26-20261223-v1/failed-cut.json)保留当时版本和原因。空响应与整点后补确认的情形已覆盖回归用例。随后提前[登记下一次收盘](../../experiments/active/exp-spike-m1d-first-seen-okx26-20261223-v1/next-cut.json)，新观测只检查 07:00 UTC，不给 06:45 补票。

新观测在收盘前预取 26 个合约的 78 组行情并计算前一时点的输入摘要，收盘后 8.375 秒记录完成。将新输入截断至上一时点得到同一摘要。原生回放覆盖 5,200 个历史决策时点，只有指定收盘能贡献新信号。该次没有新的 M1-D 事件，没有可结算收益，新增前向裁决为零。单次采集已结束，不写正式前向记录。

[原始观测](../../experiments/active/exp-spike-m1d-first-seen-okx26-20261223-v1/first-seen.json) · [校验回执](../../experiments/active/exp-spike-m1d-first-seen-okx26-20261223-v1/receipt.json)。用 `.venv/bin/python -m pytest -q tests/research_workspace/test_m1d_first_seen.py` 离线检查。首次观测只写一次，重跑历史不能产生新的首次观测。
