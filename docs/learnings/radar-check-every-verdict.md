# 用逐项分组核对 AI 看盘覆盖率

- **问题**　云带同向时，同分的观察按含币名的 ID 排序后截取六项，剩余观察从未送审。完成一次请求也无法说明逐项覆盖。
- **死胡同**　把上限调到 35 仍有同样的边界。要求模型给出 35 项的全序，在本机一次复核中超过 120 秒。逐对比较还容易把证据相同的形态排出没有依据的先后。
- **有效路径**　只合并相同来源、相同波次。一次发送共用图例和匿名特征，逐项分组。返回编号必须恰好分割输入，优先项还要通过本地条件。组内保留结构证据顺序，超时或编号不全时只保留本地观察。云带接触没有 V3 入场确认。
- **通用规则**　把扫描数、有效候选数、可核销的复核结果数和优先展示数分开。缓存绑定相同收盘时段内的本地身份与特征，避免异步返回先后影响命中。用末项入选、缺号、跨组重复、换币同特征和同币多波次做回归。
- **牵连**　[匿名复核](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/RadarReview.swift)、[证据](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/RadarEvidence.swift)、[测试](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/MarketRadarTests.swift)。更新了[此前限制送审数量的方案](radar-rank-without-pruning.md)。
