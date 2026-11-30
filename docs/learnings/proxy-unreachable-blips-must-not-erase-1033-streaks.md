# 代理短暂不可达不能清零 1033 连续故障计数；新隧道必须同步纳入并发看门狗

- **问题**：2026-11-17 `spikeok.com`、`discipline.spikeok.com` 与 `blog.spikeok.com` 一天内多次几乎同时返回 Cloudflare 1033；其中 `discipline` 在已累计 2 次 1033 后仍拖延近 6 分钟才重启，而 `blog.spikeok.com` 进程存活、`/ready` 返回 200（`readyConnections=2`），公网却长期停在 530/1033。
- **死胡同**：
  - 主站此前靠开机时抢在 Shadowrocket 接管 DNS 前拿到 4 个真实 Edge IP（`198.41.x.x`）维持稳定，但只要在 TUN 启动后重启，三条隧道就会全部改走 `198.18.0.17/18` Fake-IP（最多 2 条连接）和代理节点，代理一抖三站同断并留下本地 `ESTABLISHED` 的僵死连接。
  - 原 `decide()` 要求严格连续的 `cloudflare_1033`，只要代理抖动让中间某次探测返回 `unreachable` 就把 `failures` 直接归零；在高频抖动期这会让看门狗永远凑不齐 3 次。
  - `com.spike.journal.cloudflared`（`blog.spikeok.com`）未接入看门狗，且串行检查 3 个超时 8 秒的隧道会逼近 launchd `ExitTimeOut=10` 与 60 秒间隔。
- **有效路径**：
  - 区分“远端确实可达的非 1033 结果”（`healthy` / 其他 HTTP 状态码 / 本地源异常，必须清零 `failures`）与“本机代理短暂断流导致的 `unreachable`”（在最近一次确认 1033 后的有限宽限期 `UNREACHABLE_GRACE` 内暂停而不清零旧计数，但 `unreachable` 本身绝不触发重启）。
  - 为 `blog.spikeok.com` 增加对动态小体积 `index.xml` 的标记探活，并将三路隧道检查改为并发执行（单次探活 `timeout=6s`）。
  - 当时 `com.spike.journal.cloudflared` 仍处于 1033 僵死态，经 owner 同意后重启该连接器并验证三站恢复 200。
- **通用规则**：
  - 在本机探测也经过同一代理通道的环境里，不能把 `unreachable` 当作远端恢复的证据；只允许用明确的可达响应、本地源故障或超过宽限/休眠时间来清零 1033 连续计数。
  - 每新增一个 `cloudflared` 连接器（如 `blog.spikeok.com`），必须在同一次部署中接入并发看门狗；并注意代理层分流（`*.argotunnel.com` / `*.cftunnel.com` 直连或固定稳定节点）才是减少断连频率的根因所在，见 [each-cloudflared-connector-needs-its-own-1033-watchdog.md](each-cloudflared-connector-needs-its-own-1033-watchdog.md)。
- **牵连**：`yoyo/monitor/tunnel_watchdog.py`、`tests/monitor/test_tunnel_watchdog.py`、`yoyo/journal_blog/service_manager.py`、`~/Library/Application Support/SpikeJournal/public/tunnel-health.json`。
