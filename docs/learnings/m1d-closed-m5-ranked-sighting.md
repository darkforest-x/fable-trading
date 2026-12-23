# 排名筛选也要保留收盘前的输入与时间

- **问题**　扩大到 60 个合约并加入上周排名后，能否在下一次五分钟报价之前检出当时首次可见的信号？
- **通用规则**　先登记未来收盘点，计算排名所用的七个 UTC 日必须全部早于本周。收盘前保存原生输入的摘要，收盘后截断到同一时刻再比对。两组都使用 BTC 背景时，统计标的与首次事件须去重。没有首发只能用来检查时间和覆盖，不能记为新的胜负或盈利证据。

[一次性登记](../../experiments/active/exp-spike-m1d-rank-sighting-okx60-20261223-v1/config.json)的观察点为 2026-12-23 08:30 UTC。60 个合约的 420 个日成交额值来自 12 月 14 日至 20 日。开盘周为 12 月 21 日，180 组预载价格序列仅放内存。两组在收盘后截断到 08:15 的输入摘要都与[预先记录](../../experiments/active/exp-spike-m1d-rank-sighting-okx60-20261223-v1/before.json)一致。60 个确认收盘的读取从第 1.206 秒开始，最晚第 16.663 秒完成，首次记录在第 21.941 秒落盘。两个扫描组共有 12,566 个决策时点，其中 206 个 BTC 时点因共享上下文出现两次，去重后为 12,360 个。先前出现的两个事件没有补算。当前无新信号，没有订单、收益或前向裁决，程序已退出。

[首次记录](../../experiments/active/exp-spike-m1d-rank-sighting-okx60-20261223-v1/first-seen.json)与[回执](../../experiments/active/exp-spike-m1d-rank-sighting-okx60-20261223-v1/summary.json)只读保留。复核用 `.venv/bin/python -m pytest -q tests/research_workspace/test_m1d_rank_sighting.py`。不能通过回放生成新的首次记录。
