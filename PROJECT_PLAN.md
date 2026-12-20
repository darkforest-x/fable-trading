## Spike V6.0 离线风险研究（2026-12-20）

单项扩展 `exp-spike-mac-v6-chart-agreement-okx26-20261220-v1`。原日历不变，只补入同币同向、同一延迟报价时刻至少两个不同原生图表周期同时给出不同经济合约的宽池计划。别名不计票，同一周期只算一次。按来源还原周线计划的真实评估周期，复核 Swift、截断批次、原生合约和双触顺序。保留原付款、换币、两席主档、匹配和两组随机时钟，单独评估，不叠加其他实验。

空间诊断 `exp-spike-mac-v6-calendar-frontier-okx26-20261220-v1`。只放开原日历内的付款准入，原计划、换币、两席主档 4/8@2x7、退出和实际费用不动。分别与原顺序账户和已核过的任意跳过上限对照，检查五窗四时钟，保留允许所有原计划顺序出资的实际回放。事后路径只作容量诊断，不参与任何入场或选择。

单项扩展 `exp-spike-mac-v6-upper-relay-okx26-20261220-v1`。只向现有日历补入同币日线 M1-D 上扫恢复观察之后已确认的低周期 V3 空头。用仓内已有研究镜像临时编译背景观察，原多头日线接力、所有原计划及原交易条款不动。按 UTC 日收盘截断，零点同刻要求观察身份连续。复用原生回执、同刻条款排重、换币、已结算资金费、双触压力和两席主档 4/8@2x7，核对五段及配对、随机时钟。

成交核查 `exp-spike-mac-v6-maker-touch-okx26-20261220-v1`。只检查固定资金单的原挂单止盈价在退出当根是否有严格穿价、仅触价或未到价。按原生分腿、原成交价和原费率对账，列出主档、V5、事后压力档及配对随机对照，单列入场与退出金额。无改价、改费、改仓、改顺序或替代收益。

单项复核 `exp-spike-mac-v6-delay-price-okx26-20261220-v1`。只在占位前检查延迟报价相对于前一根五分钟收盘是否有利或持平，做多不高于、做空不低于，未通过的付款或非付款报价都不占席。保持原报价、障碍、风险和成本。按前三段锁定主档，V5 及事后压力档作对照。五段配对与随机时钟用各自前一收盘。核对最近 410 项原生确认，然后独立比较筛后与拒绝组下一根开盘、整根越界和实际分配影响。

空间诊断 `exp-spike-mac-v6-open-frontier-okx26-20261220-v1`。沿用全入场否决上限的两席、同币互斥、付款资格、原生回执、主档及六个事后压力档。只把跳过后的虚占改成不占位。分段穷举可接续的资金单并跨段携带峰值，检查严格五分钟回撤下的事后上限，核对原受限上限和配对、两组随机。只作必要条件诊断，不从最优路径提取策略。

单项复核 `exp-spike-mac-v6-symbol-replace-okx26-20261220-v1`。只有同币虚拟单挡住新付款计划时，才允许在原报价当时用该计划替换本币虚拟占位。预算不足保留旧虚单，同币实际资金单永不替换。满席异币、评分先后、成本、风险和资金单退出不变。核对五段和对应随机时钟中原冲突类型、实际替换、递补与挤出。主比较为 4/8@2x7，原账与事后压力档仅作对照。

单项复核 `exp-spike-mac-v6-virtual-first-exit-okx26-20261220-v1`。在原日历上仅把虚拟单的释放从第二腿退出提前至第一次收到分腿退出通知。只处理已经发生的通知，原有资金单仍到最后一腿才释放。同刻先释放再排序，保留同币互斥、付款条件、退出、风险与成本。核对五段四时钟、锁定 4/8@2x7、原账与事后 2/8@2x19 对照。按净权益和最大回撤判断，并拆出新增、挤出、共同单计资影响。

空间诊断 `exp-spike-mac-v6-entry-frontier-okx26-20261220-v1`。相对上一项只放开空仓时付款计划的否决权。否决后仍在原两席中虚占，不把原收款计划变成资金单。原锁定档与六个事后档核对五期四时钟，在五分钟回撤严格低于 50.1% 下计算最高期末，另核宽松值。与只否决第二单及原锁定档删单上限交叉核对。只用于排除无效方向，不将任何预知路径交给入场或选参。

空间诊断 `exp-spike-mac-v6-second-frontier-okx26-20261220-v1`。只对两席原日历中的第二资金单是否放行给出事后选择权。首单必接，否决仍占席，真实预算不足不占席。逐个空仓分段枚举，跨段传递权益与历史峰值，求严格低于 50.1% 五分钟回撤所能达到的最高期末。另列不限制回撤时的期末对照。沿用原锁定档及最近半年六个事后过线档，核对五段四个时钟和全程资金回放。只作上界诊断，不以先知解筛选参数或交易。

单项复核 `exp-spike-mac-v6-peer-relative-okx26-20261220-v1`。只在第二资金单报价时，取截至该时刻的 288 个五分钟区间，两币各自的对数收益减去同期 BTC 对数收益并乘自身交易方向。两列逐项乘积之和为正则新单只虚占，否则沿用原出资。固定原账户、计资、退出、费用与时钟。核对 4/8@2x7 主档、8/8@2x1 原账、2/8@2x19 事后压力档及配对随机。检验是否降低早期回撤且保住近期净额，不选择新参数。

因果复核 `exp-spike-mac-v6-daily-routing-okx26-20261220-v1`。从最近半年完整宽池和已有基础组出发，不从日线已入选名单倒推。对所有 V3 多头逐币逐日物理截断原生日线输入，含当日没有观察的情况。按确认时的日线状态判断，报价时仅依据当时的条款排重。再核对历史保留与排除、换币及资金单。只验证日线接力入口的完整性，宽池自身和基础组来源固定，不比较收益。

单项复核 `exp-spike-mac-v6-quote-spacing-okx26-20261220-v1`。每次报价取截至当时的 289 个五分钟收盘价，含前一日同刻。最小正价差大于原滑点空间或全日无异价则跳过该报价，不占席。原换币、付款条件、排序、退出、成本、资金规模不动。锁定档 4/8@2x7 比较五段和配对随机，原账与事后压力档只做对照。以开盘越界是否减少、净收益是否保留及回撤是否增加判定，之后的开盘和区间不得参与决策。

执行价格诊断 `exp-spike-mac-v6-open-gap-okx26-20261220-v1`。报价收盘是已知决策价格。核对其后第一根五分钟线的开盘和整根区间是否已经超出每笔原市价 5 bp 的滑点空间。固定五段原候选和两席出资名单，独立对照四个时钟，另按已登记近期七档名义金额计算受影响比重。仅用现成成交价衡量价格缺口，不改变成交条款、不试新成本、不把开盘当成可保证的成交。

因果核查 `exp-spike-mac-v6-native-prefix-okx26-20261220-v1`。原信号名单和各分支固定，分别在确认前五分钟和确认时物理截断本币与 BTC 的实际输入，核对最近半年 410 个保留候选中原生计划的首次发布和分数。信号之后才核对下根报价与条款。单独复核日线观察，按原标识关联两席资金单及关键周。只验证已选路径与输入时序，未覆盖的路由条件或被排除事件单列，不新增收益和参数比较。

敏感性检查 `exp-spike-mac-v6-week-influence-okx26-20261220-v1`。按原信号确认所在纽约周每次移除一周的所有计划和对应对照，保留跨周在仓单、换币参考账、行情与计资条款，重排原报价。锁定档四时钟五段全做，另核对最近半年六个已知过线档。计入两端不足一周的已出现信号，分解被删、后续新接和错过、共同单的净额变化。只作历史依赖性诊断，不重选参数或按收益删周。

单项复核 `exp-spike-mac-v6-m3-release-okx26-20261220-v1`。原两席日历仅增加同币反向 M3 刚消失时的现成原生计划。在原信号确认时读取纽约同周已闭合的最后两根 M15，要求前根与计划方向相反、后根明确中性。没有完整两根不补。与原计划按交易条款去重，保留原代表。换币、付款条件、虚拟占位、报价先后、退出和成本不动，只核对原锁定档 4/8@2x7。

单项复核 `exp-spike-mac-v6-peer-profit-okx26-20261220-v1`。恢复原两席顺序。已有未平资金单时，只有它在上一根五分钟收盘时计入已实现和浮动损益、已发生费用及资金费后净贡献为正，才给新单出资。同批新开没有前值，不予确认。未通过仍占原席位。固定 4/8@2x7 主比较、8/8@2x1 原账和事后 2/8@2x19 压力档。仅检验跨期回撤和收益代价，不以单独筛第二单能在主档过十万为前提。

诊断 `exp-spike-mac-v6-virtual-ceiling-okx26-20261220-v1`。只将异币满席时付款单能否替换哪一笔虚拟单的判断放开到事后任选。所有空席报价仍按原资格必接，实仓不得被替换，同币互斥。穷举至所有路径同时清空的边界，核对原方案、评分方案和最优路径。只诊断 4/8@2x7 的空间，不用于入场。

单项复核 `exp-spike-mac-v6-virtual-priority-okx26-20261220-v1`。基于原两席 4/8@2x7 账本，只在异币付款计划被满席挡住且原评分严格高于最低分虚拟单时退掉该虚拟占位，由新计划出资。虚拟同分时保留先占者，同币互斥、实仓和资金规则不动。五段历史、配对和两个随机时钟各自处理报价，预先固定规则，不按历史收益调分。记录新成交、挤掉的后续资金单与共同订单的净额变化。

诊断 `exp-spike-mac-v6-funding-distance-okx26-20261220-v1`。在原两席日历和 4/8@2x7 下，以相对原账需要改变的出资决定数为唯一变量，穷举每段原实占和虚占的全部出资子集，以精确变更数合并最高净权益。核对只删、只增两个已登记上界。单独检查原时钟与对照，不将先知路径用作入场依据。

单项复核 `exp-spike-mac-v6-peer-payer-okx26-20261220-v1`。在原 4/8@2x7 日历上，仅当另一币有更早报价且仍未完全退出的原付款方向同向资金单时，允许原收款方向的虚拟单出资。同刻不互认，新增单不能支持下一笔，零费率和缺失维持虚占。保留原有席位与所有付款单。另以固定原资金单、全部虚占任选的事后上限诊断空间，不用它决策。

诊断 `exp-spike-mac-v6-all-ceiling-okx26-20261220-v1`。相对只筛第二单的上界，只放开首单也可虚占。核算固定两席日历全部出资子集的期末上限。仍用 4/8@2x7、原生回执及四个时钟。假设预知未来，上限不作交易依据。

诊断 `exp-spike-mac-v6-second-ceiling-okx26-20261220-v1`。固定前三期选出的 4/8@2x7 和原占位、空仓必接规则。只把已有资金单时是否出资放宽到允许事后选择，在每个无持仓分界内穷举，重放整段验证期末上界。配对与随机时钟独立计算。只用于排除不可达方向，禁止将事后路径用于入场或选参。

单项复核 `exp-spike-mac-v6-no-relay-okx26-20261220-v1`。针对 TRX 和 WIF 同为第二单时的浮盈回吐，回到原账，只在另一笔资金单本身为空仓首单时允许新单获得第二单资格。第二单未完全平仓前，新来的可接计划只虚占。已有单不变，不使用首档筛选。原周期、时钟、费用、风险与三组固定档全部沿用，主比较仍是 4/8@2x7。已看过历史，只作探索。

单项复核 `exp-spike-mac-v6-second-cover-okx26-20261220-v1`。以严格两席 V5.0 为原账，主比较固定在前三期选定的 4/8@2x7，另用已知近期赢家 2/8@2x19 做压力诊断。每档只改变第二笔资金单的准入。报价时若已有未平资金风险，要求第一目标的单位净空间至少覆盖原止损的单位含费损失，否则沿用虚拟占位。按预定费类和滑点比较，不预估未来资金费。核对逐单原账和峰谷损益，保留双触压力、配对和两组随机时钟。五个旧窗口均已查看，后两期重叠 166 天，不重选参数，不作新鲜前向。

后续单项比较 `exp-spike-mac-v6-fractions-okx26-20261220-v1` 只将空仓首单比例按八等份依次设为 1/8 至 8/8，后续单按原规则。4/8、8/8 直接复用已归档的半仓和固定版，新增 600 个配置。在 800 组合上按原前三期规则统一选档，同分再优先较小首单。后两期任何越过双门槛的原时钟组额外核对极值、关键订单及历史稳定性。此轮已看过半仓结果，不能视为独立验证，不按观察到的回撤线精调小数。

后续单项比较 `exp-spike-mac-v6-opening-okx26-20261220-v1` 依据原日历第二笔资金单的历史归因，以固定系数为基线。若报价前没有未平资金风险，新单申请金额减半，否则照旧，虚拟占位不算。账户总预算不变。相同 100 组、时间段、原生回执、对照与选档方法，不结合另两项调整。已参考历史结果，只作探索。

后续单项比较 `exp-spike-mac-v6-parity-okx26-20261220-v1` 以固定系数为基线，仅移除单笔名义上限，保留止损风险预算和账户名义上限。使用相同 100 个配置、先前选档方法和历史范围，不同时使用回撤缩仓。审查极值压力与实际可交易性的缺口，不修改账户。

后续单项比较 `exp-spike-mac-v6-cushion-okx26-20261220-v1` 沿用下述 100 个配置及选档方法。只将新单的计资基数从当前权益换成当前权益的两倍减去截至报价前已见的权益峰值，最低为零。已有单不提前退出。见过前轮结果后提出，仍属探索性研究。

Owner 要求保留 V5.0、另做 V6.0 并放开影响目标的约束。按刚批准的五种仓位上限（2、4、6、10、不限）逐组比较同一个资金规模系数 1 至 20 的整数值，形成 100 个离线配置。每次报价前用盯市权益计算，单笔初始止损风险上限、总初始止损风险上限、单笔名义上限、总名义上限分别按原 1%、2%、75%、300% 同比缩放。保留同币互斥、虚拟占位、V5.0 信号及退出，固定真实费用、资金费与滑点。不改原预设，不操作账户。

按原生回执用 VectorBT 扫描。前三段完整半年（2024-12-01 至 2026-06-01 UTC）每段均未破产且最大五分钟盯市回撤低于 50.1% 的配置中，按净期末几何均值选择，同分优先更小系数和更少仓位。冻结后检验 2026-06-01 和 06-18 起的半年，二者重叠，不把各段最佳拼接。另列最近半年样本内最高值。原时钟和配对、两组匹配随机时钟独立计资，双触不利顺序复核。单期本金 1000 U，目标净期末严格超过 100000 U，回撤严格低于 50.1%。若达标仍需核验实际可交易性和独立前向证据，研究结果不得自动上线。登记见 `exp-spike-mac-v6-risk-okx26-20261220-v1`。

> **独立启动市场同步性核查（2026-12-14）**　看到预警研究结果后，另行固定一次单变量对照。保留局部突破，去掉对两组的打分选择，仅比较市场同步突破比例在 10% 以内和以上的同币时点。配对再约束涨跌方向与市场环境。属于探索性归因，规则见 `experiments/active/exp-independent-breadth-okx-20261214-v1/config.json`。

> **独立启动提前预警核查（2026-12-14）**　以全市场逐小时扫描为基础，在同一组尚未突破 24 小时高点的局部突破里，只替换一个排序指标。主要检验突破前 3 小时成交额异常，以当小时放量、3 小时相对强度为参照。先登记独立大涨的全市场分母、预警提前量和固定成交条件，逐币匹配对照。仅离线，规则见 `experiments/active/exp-independent-lead-okx-20261214-v1/config.json`。

> **M3-A 启动候选历史核查（Owner 2026-12-14）**　对纽约周一区间上破且 1H 绿云的首次候选，只替换同一小时内的排序依据。主要检验成交额突然放大，分别以相对 BTC 强度、突破前窄幅整理为单因素参照，不合并打分、不搜参数。12 月 9 日涨幅榜只作案例。按 `experiments/active/exp-m3-turnover-okx-20261214-v1/config.json` 区分成交额估算和真实报价成交额，固定延迟和期限，保留同币匹配对照与失败结果。仅离线研究，不训练、不改账户或提醒。

> **全市场报警的进场、退出与资金分配（2026-11-08）**。沿用已锁定的 BTC 和山寨规则，分别检验 BTC 趋势过滤、山寨逐币延长盈利仓、两路信号共用资金，以及 BTC 的一万点退出。另核对 BTC 与山寨各半资金能否同时保留交易频率和 9 月 16 日的行情。配置与检验口径见 `experiments/active/exp-monday-breadth-extension-20261108-v1/config.json`。

> **全市场报警机会频率版（owner 2026-11-08）**。在全市场下轨研究中增加每年 36 / 72 次的机会目标，保留真实触轨、完整观察与单仓约束，另核验 ETH 实际平仓后释放名额和四个标的共用一份资金时的频率。研究配置见 `experiments/active/exp-monday-breadth-frequency-20261108-v1/config.json`。

> **全市场下轨反转联合优化（owner 2026-11-08）**。Owner 要求开启目标模式，联合搜索初始窗口、触轨币数、确认等待、新币扩散、价格修复、持有期限及标的。用 VectorBT，先用较早年份排序，2025 确认，锁定后核对 2026；同币随机对照、独立事件与成本压力同时保留。Owner 追加授权自主设计止盈止损，检查 ATR/比例跟踪、趋势、分批留仓的实际落袋，9 月 16 日 BTC 至少 10,000 点为指定个案目标，另核对移除该事件的表现。配置存于 `experiments/active/exp-monday-breadth-optimization-20261108-v1/config.json`。

> **周一1.618收盘进场多变量优化（owner 2026-11-01）**：Owner 明确要求“针对这套逻辑做策略优化，以最大利润为目标，
> 回撤控制小于35%”。`exp-monday-limit-close-optimize-20261101-v1` 同时搜评分门槛、收回比例、止盈位置、止损档和
> 仓位（frac 份数×杠杆），只用已存框架成交；按年滚动（只用之前年份选参，套到下一年）判断样本外结果。
> 全历史最优只作上限参考，不作为可期待收益；任何模拟盘/实盘接入另需 owner 决定。

> **Owner 授权三品种 12H 分批回本基线（2026-10-26）**：BTC/ETH/XAU OKX永续，周一外部1.618首次挂单，触及当根TV默认12H（UTC00/12，北京08/20）收线；收回则余仓推含费保本，未收回也等含费回本；本轮不设兜底止损、不优化。三档目标为多头low+.618range/high/upper1618，70/15/15，空头镜像。1R=开仓价1%仅记账单位。三原生限价腿按份额汇总，记录已实现/未平仓估值、逆行、保本与未止盈，匹配随机及时间分段。配置：`experiments/active/exp-monday-12h-partial-recovery-20261026-v1/config.json`。

> **Owner 授权黄金固定四组比较（2026-10-26）**：OKX XAU-USDT 永续，外部1.618或周一区间高低点挂单 × 触及当根4H或1H收线。1%兜底止损、含费保本/回本限价、对侧周一区间止盈不变。Owner依次追加两项比较并确认使用框架；NautilusTrader直接执行，保留匹配随机与2025/2026分段，不优化、不改变实盘。配置：`experiments/active/exp-xau-monday-recovery-20261026-v1/config.json`。

> **Owner 授权 5m 1.618 针长 R 联合研究（2026-10-26）**：触价入场，插针收盘前固定百分比止损，收盘后才按针长启用1/2/3/5/7/10R目标。初始止损0.25/0.5/1/2/3/5/10/20/30%及不设作对照；下一5m收盘确认及失败平仓规则不变，确认后按已实现价格条件推含费保本。VectorBT单框架，复用原始匹配随机；2025定参、2026核对，历史已暴露。研究全部原始触价机会，不调评分、仓位、生产参数。配置：`experiments/active/exp-monday-5m-wick-r-20261026-v1/config.json`。

> **Owner 授权 V2.31 两小时浮盈与分批止盈研究（2026-10-22）**：Owner 要求最大浮盈 R 柱状图和分批次数/比例分析，随后明确取消局部高低点出场，改看持仓2h，并要求使用框架。本次复用原始五年BTC485/ETH385与匹配随机，退出改为原始影线止损或入场后120分钟清余仓。结果前固定单目标1/2/3/5/10R；两批(1,3)/(2,5)各比较25/75、50/50、75/25；三批(1,3,5)/(2,5,10)各比较25/25/50、等分、50/25/25；五批各20%；另有无TP两小时基线。原20bp成本不变，不推保本、不改入场。前三年定方案、后两年核对；历史已暴露。复用Nautilus原生订单，静态分批按原生腿加权并用三腿原生成交验证。仅离线研究，不改Pine或实盘。配置：`experiments/active/exp-range-v231-2h-mfe-20261022-v1/config.json`。

> **Owner 授权 Notion #65 BTC 区间翻身联合研究（2026-10-21）**：页面要求 BTC 永续两年、15m 影线触及六组 Fib 比例，前后两根出现勾叉，比较 2/3/5/10R 与 0.1/0.2% 缓冲。Owner 本次明确多空对称、止损取入场时最近三根已收盘15m高低点。冻结八组，沿用20bp成本和 NautilusTrader 独立持仓；按条件同时可见的首个收盘入场，重建触价前已知的周一区间。第一年选参、第二年检验；全期最好只作描述。保留勾叉单条件基线、匹配随机及同K双触敏感性。配置：`experiments/active/exp-btc-range-wick-fanshen-20261021-v1/config.json`。仅离线研究。

> **Owner 授权 Notion #62 V4 极值过滤与缩小止损联合研究（2026-10-20）**：Owner确认使用蓝色%K、只看箭头当根及之前3根，要求寻找最优参数，并明确两种缩小止损都测：降低最大结构风险上限（超限跳过）、减小结构极值外1点缓冲。本次冻结有限全因子网格：K上阈值90/94/96/96.19/98，下阈值2/4/6/10，回看0/1/2/3/5根及无过滤；风险上限2/4/6/8点；缓冲0.25/0.5/1点；沿用V3的26个10R/20R与保本退出。2024选择、2025起后段核对，独立机会/原成本/原同向确认固定，随机对照同步使用每个入场过滤。授权范围仅离线研究，不改Pine、账户、执行或生产默认。配置：`experiments/active/exp-eth5m-stoch-extreme-stop-20261020-v4/config.json`。

> **Owner 授权 Notion #62 V3 联合退出网格（2026-10-19）**：Owner 明确要求“去掉反向箭头强制退出，按每个信号独立回测，测试10R、20R止盈配合不同推保本时机，看看哪种能保住大盈利、整体净收益最高”。据此冻结 10R/20R × 不推保本或 0.5/1/1.5/2/3/5R 推开仓价/含费价，共26臂；其余入场、结构止损、8点跳过、0.2%成本、分段、数据及随机对照不变。该请求授权本次目标×保本联合研究，不授权实盘或生产改动。配置：`experiments/active/exp-eth5m-stoch-target-be-20261019-v3/config.json`。

> **Owner 授权按币种成绩作固定条件统计（2026-09-15）**：Owner 分别询问排除胜率≤10%、平均净R<−0.36、PF(R)<0.5 的币种。仅对已保存全量V8/V9账本做三条独立条件的事后统计与前一年定名单/后一年只读核对；不读新行情、不重放、不调参、不实施名单。每个阈值/模式第1次已暴露账本统计消费，原回放消费记录保留。合同：`experiments/active/exp-spike-v9-asset-exclusions-20260915-v1/PROJECT_PLAN.md`。

> **Owner 授权 ETH V9 3m/5m 固定对照（2026-09-15）**：Owner 在收到 ETH 30m/1H/4H 结果后要求“3min 5min 也跑一下”。复用原 ETH 3m OKX / 5m Binance 完整历史及分段，保持 V9 三门和原 V8 退出/0.002 成本；允许已暴露的 3m holdout 后段本次固定比较，不调参、不扩池。V9 低周期专项曝光第 1 次，固定 V9 全历史评估累计第 2 次。合同：`experiments/active/exp-spike-v9-eth-lowtf-20260915-v1/PROJECT_PLAN.md`。

> **Owner 后续授权 SPIKE V9 全量对比与 TV 保存（2026-09-15）**：完成代码后，Owner 明确要求
> “用子代理 好了之后 v9保存到tv 跑一下v9全量回测 对比一下v8”。新实验按原 3,531 流、
> UTC 2024-09-10 至 2026-09-10、原成本/退出执行 V8/V9 固定对比，记录 V9 holdout 使用第 1 次。
> 本次覆盖此前“不做对照”的范围；复用已暴露历史，不称盲测，不从结果继续调参。
> 合同：`experiments/active/exp-spike-v9-full-backtest-20260915-v1/PROJECT_PLAN.md`。

> **Owner 授权 SPIKE V9 组合升级（2026-09-15）**：Owner 对“USDC、量比＞50、UTC周日”明确要求
> “不需要对照啊 直接做”，随后要求“升级为v9”。本次将三条新入场过滤合并为 V9，并补充资产类型、
> 确认价初始风险和固定往返 0.2% 的参考成本R；继承 V8 原有结构与退出。该授权覆盖组合实现、
> 合成功能验证和版本交付，不运行新的收益对照或读取历史行情，holdout 消耗 0 次。
> 详细合同：`experiments/active/exp-spike-v9-entry-bundle-20260915-v1/PROJECT_PLAN.md`。

> **Owner 授权的 ETH 15m V13 密集启动组合实验（2026-08-21）**：Owner 在收到“密集阶段六线
> 总交叉、压缩阶段六线跨度/ATR、方向阶段净交叉与排序一致性、释放阶段价格突破及斜率/波动扩张”
> 的完整方案后明确回复“去做啊”。该回复批准把四段逻辑作为一个有记录的 composite research
> variable，相对冻结 V12F 只替换 gate；15m、原 V9 信号、ATR4/3% 止损、break-even、仓位、成本、
> cooldown 与反转全部不动。阈值只允许按预注册顺序在 2023H1/H2 选一次，2024 只验证，
> 2025-01～2026-02 只能作为已看过的 final-preholdout 描述；已消费的 `>=2026-05-04` holdout
> 不得读取、评分或调参。P0/P1 前不训练 LR/LightGBM，只落 Pine 可计算特征合同与 paper 结果。
> 预注册：`experiments/active/exp-pine-eth-15m-dense-start-v1/preregistration.json`。

> **V14 单变量释放修正（2026-08-21）**：V13 首轮明确失败后，仅把释放确认由
> `ATR[t] / prior-ATR-mean OR slope-coherence` 收紧为已在结果前由 Luna Max 独立复核提出的
> `TR[t] / ATR[t-1] >= 1 AND side breakout distance expands`；V13 选中的 `dense_l1` 密集、压缩、
> 方向阈值以及全部执行/风险参数保持不变，不做新的阈值搜索。由于 2024 与 final-preholdout 已被
> 分析者看过，V14 只能称为 analyst-exposed robustness evidence，不能称 unseen OOS。
> 预注册：`experiments/active/exp-pine-eth-15m-dense-release-v2/preregistration.json`。

> **注**(2026-07-20 更新):本文件是 07-07 定稿的路线图,按历史阅读。三阶段已全部走完:
> 2b 验收通过(07-08)→ 阶段 3 v11 池 accept 回测通过(07-18,holdout 第 5 次消耗)→
> **当前处于实盘阶段**(VPS 执行层 + 前向 100 笔新鲜裁决 + H-TIP v12 检测层实验)。
> 实时状态见 `HANDOFF.md` 顶部;本周计划见 `analysis/week_plan_20260720.md`。

> **Owner 授权的 ETH 3m pilot v2 目标重置（2026-07-29）**：owner 已明确“只需要判断
> 是不是”，并授权“弄 v2 数据集”。因此本轮不是在 v1 YOLO 上做可比的单变量调参，而是一次
> 有记录的任务定义重构：从固定右缘目标框检测改为当前 causal tip 的
> `short_start / no_start` 图像二分类，同时成组修正事件去重、序列负例与 200+60 bar
> 时间隔离。训练标签只认 owner 实际确认过的当前 tip；扫描端 `tip/tip-1/tip-2` 的定位容差
> 不得推导为事件寿命标签。该授权仅覆盖数据集构建与审计；不包含训练、阈值选择、holdout、
> promote 或实盘切换。

> **后续诊断训练授权与结果（2026-07-30）**：owner 随后明确“直接去3060跑吧”，并允许与
> PID 93656 并跑。固定配方只训练一次且不碰 holdout/promote/ACTIVE；21 epoch 早停后，固定
> p=0.50 的 val 为 TP0/FP0/TN34/FN8，未通过预注册 TP≥6/8 第一门，故按 fail-fast 停在静态
> val，不运行 smoke、不扫描阈值。详见 `analysis/p_eth3m_short_pilot_v2_cls_diag_20260730.md`。

> **失败根因复盘与数据重建门（2026-07-30）**：后续语义审计确认，当前 30 正/107 负来自
> 两个不同人工问题，provenance 对类别纯度 100%；`anchor==first_below` 构造元数据可得
> 136/137=99.27%，证明 target 与锚点生成规则混杂。按完整 `[T-199,T+60]` 暴露区间，
> 137 张只有 32 个依赖块，30 正图只有 23 块、val 正例只有 5 块。下一版必须统一逐行回答
> current-T“现在是否做空”，人工可看固定未来 3h、模型图物理截止 T；先过 240 张 D0 的
> 盲重复/source-only/依赖块 Gate，再扩 600 与 2,000。详见
> `analysis/output/eth3m_v2_problem_analysis_20260730/report.html`。

> **Owner 授权恢复 Local Signal V2 Stage A（2026-08-11）**：owner 明确允许恢复交接文档的
> 离线形态预训练。该授权是一次有记录的课程式训练恢复：Stage A 允许在历史、pre-holdout
> 窗口中看到 decision 后的真实 K，以改变 `crop_start_bar` 并打散形态位置；它只能学习表征，
> `production_eligible=false`，不得直接回测、promote、部署或写 forward。最终生产裁决仍只认
> 严格因果 Stage B + 真 tip。此前仅加右侧空白的 `causal_blank_w30_v3` 被 owner 目视否决，
> 因为框相对真实 K 线内容仍固定在最右端。

> **Owner 最终目标二次收紧（2026-08-11，覆盖上述 Local Signal V2 后续方向）**：owner 明确检测的是
> 局部“完美平台/启动形态”语义，不是盘口 tip，也不是固定坐标模板。ETH 参考的核心约 4–7 根，
> 只在两条竖线之间，禁止把右侧快速下跌包进红框。输入上下文不再固定 20–30 根，必须从最短充分
> 窗口开始动态变化；首轮候选约 14–22 根，后续继续按 precision 向更短收缩。核心结束后只允许
> **3–5 根确认，3 根优先、5 根硬封顶，6–10 根撤出**；验收分别报告 delay 3/4/5 的
> precision/recall/FP 与首次命中。后续涨跌不能自动定义核心正例。该决定同时改变目标时间语义、位置
> 分布与验收重点，已获 owner 明确批准作为有记录的多变量任务重置。昨晚 Stage A 数据、权重、
> 日志和候选挖掘继续保留并作为底座；旧 W20–30 图与原始框只作复核来源，不直接成为新训练合同。
> ETH 图是最终语义和边界参考，不替代旧资产。延迟形态模型仍为
> `production_eligible=false`；若未来接入实盘，必须以完整窗口右端作为信号时间，另行批准执行
> 延迟预算，禁止把它表述成新鲜盘口检测。
>
> **动态短窗校准结果（2026-08-11）**：首轮30张按post 3/4/5各10张、pre 6–10、旧核心5/7根
> 重渲染后，框中心自然覆盖53%–71%，说明无需固定最右或正中即可满足短延迟。但目视也确认旧核心
> proposal中仍有把启动大K包入框的噪声；这批只校准几何与上下文长度，全部禁止训练。下一门不是
> 继续调crop坐标，而是按Owner ETH语义同时裁决类别与核心边界，再生成正式短窗正/难负例。
>
> **Codex空头语义一审（2026-08-11）**：30张分为保留5、改框4、难负例候选4、多头镜像隔离17。
> 该分组只用于压缩Owner校准成本，不是金标。当前ETH例只确认空头；多头镜像在Owner选择排除、
> 独立类别或方向归一化前保持`mirror_unconfirmed`，禁止同时污染正例和负例。空头代表板确认后，
> 才把同一语义批量应用到200张审查池。
>
> **Owner确认并扩200（2026-08-11）**：Owner确认先只做空并认可代表板绿/橙/红方向；多头镜像
> 排除但不得当负例。冻结200事件已重渲染为W14–22，Codex一审得到保留40、逐图改框61、难负例
> 候选25、镜像排除74。61张已用带K线序号的工作板逐图找启动边界并重渲染，不用统一偏移；
> 新核心宽度4–7根、post保持3–5根、动态窗缩为W14–20。该确认仍是协议级而非逐样本级，故当前
> 全部不可训练；下一门是Owner验收61张新边界，并决定是否授权Codex一审结果作为正式样本标签。
> 当前200仅是从2,020个Stage-A train正事件中、符合旧框后3–5根条件的316个候选里抽出的语义
> 校准包，不是正式训练规模。人工审核页允许额外查看未来48根/12小时，但训练短窗与未来审核图
> 已按目录、manifest和SHA物理隔离；Owner确认后必须回到完整历史池扩正例与难负例。

> **Owner纠正标签血缘（2026-08-11，覆盖上段61张Codex重框下一步）**：既然原始Label Studio
> 金标及Owner逐框short裁决仍完整存在，就不得由Codex再凭视觉重画核心。新方案逐框精确联结
> `⭐原手框 ∩ Owner short`，从原手框正中心截取4–7根橙框，外层重裁W12–17，后文3–5封顶；
> 未来48根只供人工审核。当前精确交集71框，可恢复原始PNG 69框，0 holdout。旧61个橙框降为
> 失败对照，不得写入训练。Owner确认中心裁切合同后，同法扩到1,361个Owner-short独立框，再按
> 时间切分、依赖块去重并补真实背景/难负例。

> **全量中心裁切数据与首臂训练（2026-08-11）**：Owner回复“可以”后，1,361行Owner-short
> 标注全部按原框中心合同规划；15组相同市场窗+相同核心框的历史别名在split前去重，得到1,346
> 个独立目标。1,287个依赖块按85/15时间切分+150 bars purge后正例train/val/drop=
> 1,143/202/1，实际隔离162 bars；同币、同split、同W真实空背景train/val=1,143/200，2个val
> 无安全背景而诚实缺失。Owner随后明确“直接去训练吧”，3060已启动1:1 easy-negative baseline
> `owner_lsv2_short_gold_center_v1_ft`以挖hard negatives。训练40/40完成，best epoch=30；3060最终
> best复验P/R/mAP50/mAP50-95=0.8508/0.9035/0.9224/0.7302，Mac独立复验=
> 0.8467/0.9024/0.9206/0.7294，best SHA=`da278820…fc65b4`。该高分只来自easy-negative val，
> 不能晋升；按交接规范，第二臂才使用1:2/1:3且hard negative占大头。未读holdout、未promote、
> 未改ACTIVE、未部署。

# 项目路线图（三阶段）

原则：每阶段有明确验收标准，不通过不进入下一阶段；单变量实验纪律；极简实现。

**架构决定（项目所有者，2026-07-07）**：保留 YOLO，采用两阶段架构——
"检测层"（YOLO 找双均线密集区域）+ "判断层"（数值特征分类器判断是否会真正启动）。
检测层解决旧项目"固定框假检测"的问题；判断层解决"图形好看 ≠ 会涨"的问题。

## 阶段 1：P0 alpha 检验（已完成，2026-07-07）

**目标**：回答"人工标注的'完美启动结构'正样本，其未来收益分布是否显著优于同规则预筛的负样本"。

**结论**（详见 `analysis/p0_alpha_report.md`）：

- 收益端（future_favorable_pct，MFE）：**无 alpha**。合并去重 301 正 / 1365 负，
  Mann-Whitney p = 0.844，rank-biserial r = −0.007，正负样本中位 MFE 几乎相同（1.79% vs 1.73%）；
- 风险端（future_adverse_pct，MAE）：**有显著 alpha**。p ≈ 9.2e-14，r = +0.274，
  正样本中位回撤 −0.39% vs 负样本 −1.19%；
- 判定：人工标签识别的是"跌不动的点"而非"会涨的点"，**不能直接当判断层的分类目标**。

**对阶段 2 的直接影响**：判断层标签采用 **triple-barrier 结果导向标注**（P0 无收益端 alpha 触发的路线）；
人工标签降级为辅助过滤/特征。

## 阶段 2：两层架构

### 2a 检测层：YOLO 检测双均线密集区域

- **标注全自动、规则化**：按明确的均线间距阈值（如 fast_spread / full_spread 上限）在
  历史 K 线图上自动生成标注框，框的位置和宽度随真实密集区变化（不再是固定右缘竖条）；
- 样本量可达数万（旧项目合成数据 mAP50 0.98 已证明 YOLO 能学会这类几何模式）；
- 关闭 fliplr/mosaic/hsv 等破坏时间方向与红绿语义的增强；
- 检测层只回答"哪里有密集区"，**不做任何涨跌判断**。

**验收标准（2a）**：

- 真实数据验证集 mAP50 ≥ 0.90，且与纯规则扫描（同阈值直接算指标）对照，检出一致率 ≥ 95%——
  YOLO 在这里是规则的视觉替身，一致率低说明标注生成或训练有 bug；
- 验证集按时间切分，禁止随机切分。

### 2b 判断层：密集区域 → "是否会真正启动"分类器

- 对检测层输出的每个密集区域，从 OHLCV 直接计算数值特征：均线间距序列（收敛速度/形态）、
  密集持续根数、量比/量能 z 分数、波动率位置、与慢速均线的相对位置等
  （P0 已验证 ma_spread_pct 与未来 MFE 的 Spearman ρ≈0.4，特征路线有依据）；
- 轻量分类器（LightGBM 起步）；
- **标签：triple-barrier**（止盈/止损/超时，标签 = 先触哪个障碍），直接对齐交易盈亏；
  这是 P0 结论决定的——人工标签无收益端 alpha，不能当主目标。
  人工标签可作为可选辅助特征或风控叠加（其"低回撤"信息真实存在），须单变量验证增益；
- 按时间切分训练/验证，禁止随机切分；特征与标签严格无前视。

**验收标准（2b）**：

- 时间外验证集 AUC 显著 > 0.5（置换检验 p < 0.01）；
- top-decile 信号的 triple-barrier 期望收益扣除 0.2% 往返成本后为正；
- 每次特征/参数改动记入实验日志（单变量纪律）。

### 2b-v2 迭代（项目所有者决策，2026-07-07）

2b-v1 结论"有信号、没利润"（holdout AUC 0.591 / p=0.002，但 top-decile 净收益 -0.11%）。
三项决策：

1. **障碍结构**：TP 4×ATR / SL 2×ATR + `atr_pct ≥ 0.0015` 下限过滤
   （中位毛利 TP ≈ 1.13%，为成本 0.2% 的 5.6 倍；下限保留约 83% 样本）；
2. **数据补齐**：`src/data/fetch_okx.py` 拉取 ~55 币种 400 天 15m 历史至 `data/kline_fetched/`
   （沙盒无法访问 OKX，需在本机运行）；
3. **候选池**：新增 expanded 阈值预设（strict 的 ~1.6 倍放宽，本项目自定义，非旧项目移植）。

**实验矩阵**（新数据上）：strict × v2 障碍、expanded × v2 障碍，各自独立训练评估；
两池对比回答"扩池收益是否大于基线稀释代价"。

**holdout 诚实声明**：v1 的 holdout（≥2026-05-04）已消耗一次；新数据向过去补齐，
向未来仅多 4 天，时间上无法完全换新 holdout。缓解：标签结构已变（新障碍），
且 v2 全程只允许在最终对照时各评估 holdout 一次。此风险记录在案。

## 阶段 3：回测框架 + 冻结 holdout + 实验纪律

**目标**：把"检测层 + 判断层"整条流水线放进带成本的事件驱动回测，得到可信的样本外绩效。

**做法**：

- 简单事件驱动回测（taker 费 + 滑点 + 资金费近似），检测 → 判断 → 持仓 → 平仓全链路；
- **冻结 holdout**：留出最近 N 个月数据，全程不参与检测层标注阈值调整、判断层调参，
  只在最终验收时跑一次；
- **单变量实验纪律**：每次只改一个变量（一个特征、一个阈值、一个参数），
  实验记录（假设/改动/结果）追加到实验日志，无论成败都保留。

**验收标准**：

- holdout 上（仅跑一次）：扣费后收益为正，PF ≥ 1.3，最大回撤 ≤ 20%，交易数 ≥ 100 笔；
- 不满足则回到阶段 2，禁止在 holdout 上迭代。
# Owner-approved grouped 15m confluence screen (2026-09-04)

The Owner explicitly authorized one grouped multifactor/feature-engineering
screen for the BTCUSDT.P 15m high-recall entry system. The execution contract
is frozen at EMA30 `state_reset3` entries plus the SMA60
`ma_trail1_after_2atr` runner; the registered feature bundle is the experiment
factor. The screen covers K1→K2 relations, trend maturity, completed 1h context,
volatility, participation, structure/momentum, ETH market resonance, sequence
shape and calendar context. It uses expanding-time OOF development, a committed
single nomination before the 2024 replay, multiplicity correction, and matched
random controls. Repository holdout, promotion, TradingView overwrite, forward
state and live execution remain out of scope.


## Owner授权记录：MA3R负例修复（2026-09-22）

Owner在“训练图片没加负样本？”后明确“重新做吧”。按原1500启动门槛与两组3060训练授权，开启独立 exp-ma-profit3r-negatives-20260922-v2，仅补同一冻结训练候选总体的已解析收益目标反例。旧正例/val/test/成本/障碍/配方保留，零负例拒绝开训，人工旧标签不自动重解释。P0/P1全局资格、promote和生产纪律不变。原positive-only是助手误解，不是Owner要求。见新实验plan及analysis/p1_ma_profit3r_negatives_redo_20260922.md。

## Owner-authorized confirmed-entry/score comparison (2026-10-26)

Owner asked to replace touch-limit entry with completed5m confirmation entry,
use actual entry-to-bearish-pin-low as1R, and include the existing score filter.
The bounded research jointly changes entry timing and its now-known risk;
1/2/3/5/7/10R targets and fixed versus post-entry fee-protection are enumerated
before execution. Frozen5m score coefficients and threshold are compared with
unfiltered and scorable-only cohorts, never retrained or optimized. Long is
primary, short is the explicit mirrored supplementary cohort. Existing matched
random submissions, fees and data are reused; market entry incurs taker fees
and separately stated10bp adverse slippage. Select2025/check2026, independent
R/notional outcomes only, no funded-account or deployment change.

## Owner-authorized Monday keypoints with known stop risk (2026-10-26)

Owner requests the existing Monday key targets instead of fixedR targets,
retaining confirmed5m market entry and the known bearish pin low stop, and
asks whether the larger same-risk position increases profit. Reuse all prior
admitted events/scores, exact5m order-ledger targets and matched controls.
Five targets x the two unchanged BE policies; native framework quantities use
an illustrative100USDT planned stop loss including both commissions and stop
slippage. No account risk fraction is assumed. Frozen R-target fills supply
the unchanged baseline by linear risk normalization only, without replay.
Primary objective is2025 mean PnL per planned risk per resolved opportunity;
pre-entry target-passed/fee-insufficient skips count zero, boundaries remain
missing, and2026 is checked without reselection. Research only.
