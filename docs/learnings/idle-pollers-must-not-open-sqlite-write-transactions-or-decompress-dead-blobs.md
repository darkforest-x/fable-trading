# 空闲后台轮询不能开 SQLite 写事务或全量解压静态缓存

- **问题**：监控工作台主进程在低访问状态下持续占用约 27%–38% CPU，且 `sample` 栈和 `ps -M` 显示大量内核态文件开关/WAL 耗时与 `libz` 解压开销。
- **死胡同**：单看高频 WS 回调里的 `validate()`（170 msg/s 下 1 分钟仅占 0.04s CPU）容易误判热点位置；必须用线程 CPU 统计与栈采样定位真实调用。
- **有效路径**：定位到两类无用空转：① 上游扫描器停用后 `monitor.sqlite3` 的 95.7 MB `candle_checkpoints` 已 12 天未变更，`altcoin_leader_service` 仍每 60 秒全量读取解压再丢弃；先校验文件 `stat` + `(COUNT(*), MAX(updated_ms))`（且确认 `max_updated_ms <= now`）未变即跳过。② 通知线程每 `0.2s`/`1s` 进 `pending_notice()` 开 `BEGIN IMMEDIATE` 写锁清理/查询空表；拆为极轻量只读检查，队列空时挂在 `threading.Event.wait(15)`，在写入新触价或改开关时 `set()` 立即唤醒，有待发项时保持 1s/按 `due_ms` 精度发送。
- **通用规则**：判断常驻服务 CPU 瓶颈先看 `ps -M` + `sample` 栈分布；所有轮询消费者必须把“只读廉价水位检查 / 事件唤醒”放在 `BEGIN IMMEDIATE` 写事务或百兆级解压之前。
- **牵连**：`yoyo/monitor/altcoin_leader_service.py`、`yoyo/monitor/monday_fib.py`、`yoyo/monitor/monday_fib_service.py`、`yoyo/monitor/month_first_week_1618.py`、`yoyo/monitor/month_first_week_1618_service.py`。
