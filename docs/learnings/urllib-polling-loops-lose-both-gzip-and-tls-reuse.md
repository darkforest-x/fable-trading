# 高频轮询不能用标准库 `urllib.request`，它同时丢失 gzip 与连接复用

- **问题**：长驻服务每天吃掉数 GB 代理流量且单轮耗时高：`discipline_app` 每 2 秒轮询 OKX `tickers` 日耗约 4–5 GB；`breadth_ema20` 每 5 分钟并发拉 522 币 Binance K 线单轮约 2.13 MB、耗时约 14 秒。
- **死胡同**：第一反应误以为是 `tickers` 本身必须改连全市场 WebSocket，或者小接口 `271 B` 的 Binance 响应不可能太耗流量。实测发现：全市场 529 币订阅 `tickers` WS 仅 10 秒就涌入 5.84 MB（约 47 GB/天），比 REST 更耗；而 522 次 Binance 小请求每次都要外加 ~3 KB 的 TLS 握手与 HTTP 头，实际开销超过响应体 10 倍以上。
- **有效路径**：Python 标准库 `urllib.request` 默认既不带 `Accept-Encoding: gzip`（OKX `tickers` 158.2 KB vs gzip 38.2 KB），也不复用 TCP/TLS 连接池。改用持久化 `httpx.Client`（自动 gzip + Keep-Alive）或带连接池的 `requests.Session`（`pool_maxsize=MAX_WORKERS`，且禁用 cookiejar 写入避免多线程锁竞争），无需改变轮询周期或业务语义即可立降 75%–80% 流量并消除逐次建连延迟。
- **通用规则**：排查后台大流量或高并发耗时时，先同时抓“带/不带 gzip 响应体字节”和“实际进程增量字节”；凡是高频或并发外部 HTTP 轮询，一律禁止使用无连接池、无 gzip 的 `urllib.request`。
- **牵连**：`yoyo/discipline_app/market.py`（`httpx.Client`）、`yoyo/monitor/breadth_ema20_feed.py`（`requests.Session`）；测试如通过构造函数或函数注入假数据则不受影响。
