(() => {
  'use strict';

  const theme = document.getElementById('theme');
  const root = document.documentElement;
  if (theme) {
    theme.hidden = false;
    theme.setAttribute('aria-pressed', String(root.dataset.theme === 'dark'));
    theme.addEventListener('click', () => {
      const dark = root.dataset.theme !== 'dark';
      root.dataset.theme = dark ? 'dark' : 'light';
      root.classList.toggle('dark', dark);
      theme.setAttribute('aria-pressed', String(dark));
      try { localStorage.setItem('spike-theme', root.dataset.theme); } catch {}
    });
  }

  /* ==========================================================================
     Left Sidebar Collapse / Expand Toggle
     ========================================================================== */
  const guideEl = document.getElementById('models-guide') || document.querySelector('.guide');
  const sidebarToggleBtn = document.getElementById('sidebar-toggle');
  const sidebarToggleText = document.getElementById('sidebar-toggle-text');
  const sidebarCollapseInline = document.getElementById('sidebar-collapse-inline');

  function setSidebarCollapsed(collapsed) {
    if (!guideEl) return;
    guideEl.classList.toggle('is-sidebar-collapsed', collapsed);
    if (sidebarToggleBtn) {
      sidebarToggleBtn.setAttribute('aria-expanded', String(!collapsed));
    }
    if (sidebarToggleText) {
      sidebarToggleText.textContent = collapsed ? '展开侧栏' : '收起侧栏';
    }
    try {
      localStorage.setItem('spike-models-sidebar-collapsed', collapsed ? '1' : '0');
    } catch {}
    requestAnimationFrame(() => {
      if (typeof positionIndicator === 'function') positionIndicator();
      if (typeof drawMindmapLinks === 'function') drawMindmapLinks();
    });
  }

  if (guideEl) {
    try {
      if (localStorage.getItem('spike-models-sidebar-collapsed') === '1') {
        setSidebarCollapsed(true);
      }
    } catch {}
  }

  sidebarToggleBtn?.addEventListener('click', () => {
    const next = !guideEl?.classList.contains('is-sidebar-collapsed');
    setSidebarCollapsed(next);
  });

  sidebarCollapseInline?.addEventListener('click', () => {
    setSidebarCollapsed(true);
  });

  /* ==========================================================================
     Interactive Multi-Level Mindmap & Decision Tree Engine
     ========================================================================== */
  const NODE_SPECS = {
    root: {
      chain: ['root', 'b2', 'b2_fake'],
      leafParent: 'b2_fake',
      tone: 'blue',
      badge: '总树根 · 系统核心哲学',
      metric: '5大主干 · 14个决策分支 · 6大候选模型',
      title: '🎯 我们的交易决策系统：从“想赚钱”转向“做正确的事”',
      desc: '每一笔交易从树根出发向右逐级过筛：先过状态与预算门禁 → 判断有没有行情/什么行情 → 对齐候选模型与时段 → 按止损距离定仓与挂单 → 盘后盲审闭环。',
      b1: ['1. 第一层：盘前门禁', '睡眠充足、距上笔止损 >30m、未连亏2笔、单笔风险 ≤1%R 方可看盘。'],
      b2: ['2. 第二层：市场天气分流', '区分单边趋势、极端恐慌、区间假突破与死水横盘；死水期 100% 空仓等雷达。'],
      b3: ['3. 第三层：候选模型与时段', '4H/12H 定方向，5m/15m/1H 等收盘与 Stoch 勾叉；6大候选插槽逐个用 ≥100 例定稿。'],
      b4: ['4. 第四/五层：仓位死锁与复盘', '高盈亏比长线配 1x–1.5x 宽损，高胜率收回配 6份×3x；盘后遮住盈亏按过程打分。'],
      source: '全系统总览 · 点击左侧任意树枝查看对应深度细则',
      link: '#stage-scenarios',
      linkText: '向下浏览详细章节 ↓',
      breadcrumb: 'Root ➔ 我们的交易决策系统（点击任意子节点切换分支路径）',
      note: '点击树上任意节点可展开/高亮整条决策路径；点击主干右侧 ▾ 可折叠子分支。'
    },
    b1: {
      chain: ['root', 'b1', 'b1_pass'],
      leafParent: 'b1_pass',
      tone: 'profit',
      badge: '分支 01 · 盘前硬门禁',
      metric: '一票否决制 · 694笔急迫重开亏-6,993U',
      title: '01 盘前门禁：决定今天能不能打开交易软件',
      desc: '看图之前先检查“人”和“总风险预算”。多数大亏不是模型失效，而是在不该交易的状态下强行开单。',
      b1: ['1. 生理与情绪自检', '睡眠 ≥6.5h，无“今天必须把昨天的亏赚回来”的报复欲。'],
      b2: ['2. 强制冷却窗口', '刚大赚平仓后、或刚止损后 ≤30 分钟内，强制离开屏幕。'],
      b3: ['3. 组合合并风险', '把现有同方向持仓和拟开新仓放进同一不利行情，合计亏损不超当日上限。'],
      b4: ['4. 日内停手红线', '单日连亏 2 笔或累计满 3 笔，当即结束今日交易。'],
      source: '实证依据：6,635笔交割中 >10笔/日极高概率亏损，亏后30m重开胜率仅27%',
      link: '#stage-locks',
      linkText: '查看四条防亏红线 ↓',
      breadcrumb: 'Root ➔ 01 盘前门禁 ➔ ✅ 状态与风险预算合格',
      note: '盘前门禁是一票否决开关：状态不对或预算已满时，后面任何漂亮图形都不看。'
    },
    b1_pass: {
      chain: ['root', 'b1', 'b1_pass'],
      leafParent: 'b1_pass',
      tone: 'profit',
      badge: 'GATE 01 放行 · 允许看盘',
      metric: '单笔风险 ≤ 1.0% R · 低频 1–3 笔/日',
      title: '✅ 状态与风险预算合格 ➔ 放行进入第 02 层市场天气判研',
      desc: '身心平静且风险额度充裕。今天只等事先约定的那 1–2 种场景，即使全天没触发也算满分完成练习。',
      b1: ['1. 盘前约定动作', '开盘前写下今天只练哪一个动作（如“只等周一下轨收回”或“只做 4H 顺势回踩”）。'],
      b2: ['2. 风险额度锁定', '预先写明本笔最大允许亏损 U，用止损距离倒推张数。'],
      b3: ['3. 成本预先计入', '估算开平手续费（Maker 2bp / Taker 5bp）与资金费，净空间够才做。'],
      b4: ['4. 允许空仓收盘', '条件未齐时安心空仓，绝不为了“今天还没开张”凑单。'],
      source: '关联行动手册：01 盘前定界 · 设好当天的风险上限',
      link: '#stage-mindset',
      linkText: '查看盘前定界三步曲 ↓',
      breadcrumb: 'Root ➔ 01 盘前门禁 ➔ ✅ 状态与风险预算合格（放行）',
      note: '近 60 日统计中，单日 1–3 笔的低频克制日是唯一稳定净盈利的频次档位。'
    },
    b1_lock: {
      chain: ['root', 'b1', 'b1_lock'],
      leafParent: 'b1_lock',
      tone: 'loss',
      badge: 'GATE 01 熔断 · 强制 0 仓锁屏',
      metric: '历史 694 笔亏后≤30m重开净亏 -6,993U',
      title: '❌ 触发情绪或频次熔断 ➔ 立即锁屏离开，严禁看小周期图',
      desc: '当你刚大赚平仓飘飘然、或刚被止损想立刻扳回来时，你的眼睛会把任何未收盘杂波看成“千载难逢的机会”。',
      b1: ['1. 大赚平仓后熔断', '历史大回撤（11-05、06-05）全在大赚后反手抄底；止盈后至少休息 1 根高周期 K 线。'],
      b2: ['2. 止损后 30m 冷却', '上一笔亏损后 30 分钟内同向重开 694 笔净亏 -6,993.38U，胜率从 36.9% 跌至 27.0%。'],
      b3: ['3. 连亏 2 笔停手', '连续 2 笔止损说明今日节奏或震荡环境与策略冲突，停手复查。'],
      b4: ['4. 物理隔离动作', '核实无遗留挂单后直接关闭交易端与 K 线软件。'],
      source: '实证来源：OKX 母子账户 6,635 笔真实交割再入场审计',
      link: '#stage-locks',
      linkText: '查看锁 01 与锁 02 详情 ↓',
      breadcrumb: 'Root ➔ 01 盘前门禁 ➔ ❌ 触发情绪或频次熔断（强制 0 仓）',
      note: '熔断触发时唯一正确的动作就是关机休息，任何“再试最后一小单”都是大亏起点。'
    },
    b2: {
      chain: ['root', 'b2', 'b2_fake'],
      leafParent: 'b2_fake',
      tone: 'blue',
      badge: '分支 02 · 市场天气核心分流',
      metric: '4 类标准天气 · 独立应对方法',
      title: '02 市场天气分流：有行情怎么打、没行情怎么等',
      desc: '先看 4H/12H 结构、纽约周一区间与全市场广度报警，把当下市场归入 4 类场景之一，每个场景只调用匹配的模型。',
      b1: ['1. 没行情·低波死水', '区间中部横盘、均线缠绕、无广度报警 ➔ 100% 空仓离屏，设提醒等待。'],
      b2: ['2. 有行情·极端恐慌共振', '5m ≥25币触 1.618 或下轨宽度达标 ➔ 禁接首刀，等群体收回做 MODEL-05/02。'],
      b3: ['3. 有行情·区间假突破', '周二至周五刺穿周一 1.618 后收回 ➔ 做 MODEL-02/06 吃边界/0.618/中点。'],
      b4: ['4. 有行情·单边趋势扩散', '4H/12H 云带同向展开或放量破 4H 线 ➔ 做 MODEL-01/03/04 顺势拿波段。'],
      source: '对应第 02 章：四类市场场景应对矩阵',
      link: '#stage-scenarios',
      linkText: '查看场景应对矩阵 ↓',
      breadcrumb: 'Root ➔ 02 市场天气分流（点击右侧 4 种天气查看独立应对）',
      note: '不要在震荡市格局单边，也不要在单边暴跌市左侧窄止损接飞刀。'
    },
    b2_idle: {
      chain: ['root', 'b2', 'b2_idle'],
      leafParent: 'b2_idle',
      tone: 'loss',
      badge: '场景 04 · 没行情时的标准应对',
      metric: '≤15m 碎单历史净亏 -24,531U',
      title: '🛑 没行情·低波死水横盘 ➔ 100% 空仓离屏，到底应该等什么？',
      desc: '没有行情时硬找单做，是贡献 -35,479U 手续费和 -24,531U 短碎单亏损的最大元凶。没行情时“空仓等待”就是正在执行策略。',
      b1: ['1. 识别没行情的标志', '价格处于周一区间正中间（0.3–0.7）、均线水平缠绕、全市场无广度报警、找不到清晰失效位。'],
      b2: ['2. 应该等什么（一）：时间锚点', '等纽约周一 24 小时走完冻结本周 H/Low 区间；或等 4H / 12H K 线整点收盘。'],
      b3: ['3. 应该等什么（二）：空间与广度', '等价格走出区间刺穿 1.618 外沿、或触及 4H 主趋势线、或触发 ≥25 币全局报警。'],
      b4: ['4. 具体动作', '设好 TradingView / 监控看板的价格与收盘提醒，关掉 1m/5m 图表去工作或休息。'],
      source: '关联行动手册：03 等待条件 · 主动给自己一个空仓时段',
      link: '#stage-scenarios',
      linkText: '查看场景 04 空仓规范 ↓',
      breadcrumb: 'Root ➔ 02 市场天气分流 ➔ 🛑 没行情·低波死水（100% 空仓等雷达）',
      note: '没行情时忍住不下一单，等于直接省下被手续费和假突破磨损的本金。'
    },
    b2_panic: {
      chain: ['root', 'b2', 'b2_panic'],
      leafParent: 'b2_panic',
      tone: 'blue',
      badge: '场景 02 · 极端恐慌共振应对',
      metric: 'breadth-ema20 398次事件 +466.6% · 2026胜率64.6%',
      title: '⚡ 有行情·极端恐慌共振 ➔ 路由至 MODEL-05（下轨宽度）& MODEL-02',
      desc: '全市场集体急跌刺穿周一下轨 1.618，散户恐慌止损盘涌出。此时赔率极佳，但必须等“杀跌衰竭/群体收回”确认后再进。',
      b1: ['1. 全局吹哨信号', 'spike_alert 5 分钟内 ≥25 币同向触及 1.618 全屏报警，或 breadth-ema20 监控触发。'],
      b2: ['2. 严禁左侧接第一刀', '暴跌当根 5m 往往还有惯性深针，不挂窄损盲接，等窗口期后无新币破位且 ≥75% 触轨币收回。'],
      b3: ['3. 仓位与分槽隔离', '按 breadth-ema20 双袖套（BTC + 分散山寨篮子）或 live-wick6x3 6份×3倍分槽进场。'],
      b4: ['4. 退出规则', 'breadth-ema20 最长持 144h(6天) 或首腿限价止盈+6%保护；live-wick 近侧边界/中点止盈。'],
      source: '实证来源：strategy-booklet/breadth-ema20-data.json (398次事件)',
      link: '#model-e',
      linkText: '定位至 MODEL-05 详情 ↓',
      breadcrumb: 'Root ➔ 02 市场天气分流 ➔ ⚡ 有行情·极端恐慌共振 ➔ MODEL-05 / 02',
      note: '2026 年 breadth-ema20 实盘含资金费口径 48 次事件胜率 64.58%，最大回撤仅 6.59%。'
    },
    b2_fake: {
      chain: ['root', 'b2', 'b2_fake'],
      leafParent: 'b2_fake',
      tone: 'profit',
      badge: '场景 03 · 区间假突破主战路径',
      metric: '4H 1,000笔 / 12H 645笔 / live-wick 400笔',
      title: '🔄 周一区间假突破 ➔ 路由至 MODEL-02（周一 1.618 收回与 0.618 适配）',
      desc: '纽约周一完整高低点冻结后，周二至周五价格首次刺穿 1.618 扩展位。不左侧盲挂窄止损接刀，等右侧收盘确认收回后博取均值回归。',
      b1: ['1. 触发与确认', '路线A：4H/12H 收盘收回 1.618 内侧；路线B：5m 收盘评分≥0.5 且穿幅<30% 进场，下一根 1H 收回确认。'],
      b2: ['2. 硬性止损与仓位', '4H/12H 用固定 3% 止损；live-wick 用 6份×3倍（初始 -20% 兜底，1H 收回后移损至 1.618）。'],
      b3: ['3. 0.618 / 中点止盈挂单', '浅穿(<1.5%)挂限价止盈区间中点 EQ；深穿挂近侧周一边界；或区间内 0.618 平 80% + 对侧 1.13 留 20%。'],
      b4: ['4. 失效推翻与红线', '禁周一未走完提前开单；禁 5m 针尖窄损（6h 内 76%–81% 被扫）；1H 未收回立即离场不死扛。'],
      source: '实证来源：exp-binance-monday-wick-fixed3-near / live-wick6x3',
      link: '#model-b',
      linkText: '定位至 MODEL-02 详情 ↓',
      breadcrumb: 'Root ➔ 02 市场天气分流 ➔ 🔄 有行情·周一区间假突破 ➔ MODEL-02 周一1.618收回',
      note: '拒 5m 针尖窄损（6h 扫损率 76%–81%）；改用 4H/12H 收回+3%固定损或 live-wick6x3 5m收盘+1H收回确认。'
    },
    b2_trend: {
      chain: ['root', 'b2', 'b2_trend'],
      leafParent: 'b2_trend',
      tone: 'blue',
      badge: '场景 01 · 单边趋势扩散应对',
      metric: '12H云带 1,569笔 / 4H破线 1,402笔 / 1H回踩 14,502笔',
      title: '🚀 有行情·单边趋势扩散 ➔ 路由至 MODEL-01 / 03 / 04 顺势波段',
      desc: '大周期（4H/12H）方向已经明确展开。此时唯一任务是“顺大势找回踩或真突破切入，拿住 ≥1h 至数天的波段肥尾”，绝不逆势摸顶做空。',
      b1: ['1. 长线云带波段 (MODEL-04)', '12H EMA20/50 云带 × 周一 1.618 首信号收回，1x–1.5x 低倍宽损，2R 分批 + 云带反穿退出。'],
      b2: ['2. 趋势线真突破 (MODEL-03)', '1H/4H 放量突破 4H 主下降压力线（当根阳线实体 ≥2×ATR 且 BTC 4H 云带偏多），11根低点止损。'],
      b3: ['3. 均线密集顺势回踩 (MODEL-01)', '1H/4H 均线多头排列，15m/5m 密集发散后首次回踩不破 + Stoch 极值勾叉企稳。'],
      b4: ['4. 铁律禁区', '2,110 笔实验证伪“4H 压力线首次触达摸顶做空”（-0.26R，p=0.0000），单边市严禁猜顶！'],
      source: '实证来源：exp-cloud-close-drawdown-bounds / exp-trendline4h-cloudflip',
      link: '#model-c',
      linkText: '定位至趋势候选模型 ↓',
      breadcrumb: 'Root ➔ 02 市场天气分流 ➔ 🚀 有行情·单边趋势扩散 ➔ MODEL-01 / 03 / 04',
      note: '你的真实账本中 ≥1h 波段单净赚 +20,887.51U（其中 21 天 BTC 空单单笔 +29,003U），证明拿住波段是核心优势。'
    },
    b3: {
      chain: ['root', 'b3', 'b3_slots'],
      leafParent: 'b3_slots',
      tone: 'blue',
      badge: '分支 03 · 候选模型与周期配合',
      metric: '第 3 层待筛选定稿 · 每模型 ≥100 例门槛',
      title: '03 候选模型与时段：大小周期怎么配合、6 大模型插槽如何筛选',
      desc: '第 3 层模型池采用模块化插槽管理：大周期定方向与位置，小周期配勾叉等收盘确认；每个候选模型用 ≥100 个正反历史例子逐个验收定稿。',
      b1: ['1. 大周期定方向 (4H/12H)', '先在 4H/12H 标出摆动高低点、EMA20/50 云带、4H 压力线与纽约周一 1.618 边界。'],
      b2: ['2. 小周期与勾叉确认', '到关键位后切 1H/15m/5m 等收盘企稳，配合 Stoch(5,3,3) <20 绿勾 / >80 红叉共振。'],
      b3: ['3. 时段纪律', '短中线锁周二至周五清醒值守窗（1m 全禁）；长线锁 UTC 4H / 北京 08:00·20:00 的 12H 收盘。'],
      b4: ['4. 6 大候选插槽', '01均线密集 · 02周一1.618/0.618 · 03趋势破位 · 04 12H云带 · 05全局宽度 · 06月首周。'],
      source: '对应第 03 章：候选模型工坊与前端在跑策略盘点',
      link: '#stage-models',
      linkText: '进入候选模型工坊 ↓',
      breadcrumb: 'Root ➔ 03 候选模型与时段 ➔ 🧩 6 大候选模型插槽（待筛选定稿）',
      note: '不把未验证或含同根 5m 前视的回测复刻账户（如原 8 个模拟盘）当成实盘可下单规则。'
    },
    b3_mtf: {
      chain: ['root', 'b3', 'b3_mtf'],
      leafParent: 'b3_mtf',
      tone: 'blue',
      badge: '大小周期与勾叉联动法则',
      metric: '4H/12H 背景 + 1H/15m/5m 收盘 & Stoch(5,3,3)',
      title: '🔗 大方向怎么做、小周期怎么做、几个周期的勾叉信号如何判断？',
      desc: '杜绝“看 5m 涨了就追、跌了就砍”的局部盲视。必须建立“高一级别给方向和关键位 → 小级别在关键位给收盘与勾叉触发”的二级联动。',
      b1: ['1. 大方向怎么做 (4H / 12H)', '高一级别只回答两个问题：① 当前是顺势段还是区间边沿？② 哪一个价格被收破代表大结构失效？'],
      b2: ['2. 小周期怎么做 (1H / 15m / 5m)', '价格未到大周期关键位前，小周期一切波动皆为噪音；到达关键位后，等小周期 K 线完整收盘确认。'],
      b3: ['3. 勾叉信号如何判断 (Stoch 5,3,3)', 'Pine V1.7 规则：K 与 D 均 <20 金叉且下影刺穿下轨画绿勾 ✓（做多确认）；均 >80 死叉且上影刺穿上轨画红叉 ×（做空确认）。'],
      b4: ['4. 多周期勾叉冲突处理', '当 5m 勾叉与 4H/12H 主趋势相反且不在 1.618 极值外侧时，一律服从高周期，忽略逆势小勾叉。'],
      source: '代码与指标实现：yoyo/evaluation/pine/spike_signal_cloud_v1_7.pine',
      link: '#model-a',
      linkText: '查看模型中的周期勾叉应用 ↓',
      breadcrumb: 'Root ➔ 03 候选模型与时段 ➔ 🔗 大小周期与多周期勾叉配合',
      note: '盘中未收盘前的勾叉预览可能随价格跳动消失，一切以 K 线走完收盘那一刻为准。'
    },
    b3_clock: {
      chain: ['root', 'b3', 'b3_clock'],
      leafParent: 'b3_clock',
      tone: 'blue',
      badge: '短长线时段实证结论',
      metric: '48 组跨年时钟检验 Holm p = 1.0',
      title: '🕒 短线应该固定什么时间段？长线什么时候做？',
      desc: '仓内对 638 合约 + BTC/ETH 长历史做了 48 组北京时间入场时段检验：不存在跨年稳赚的“神奇固定小时”，真正有效的是“事件窗口 + 个人状态时段”。',
      b1: ['1. 短中线固定星期窗口', '周一 1.618 家族锁定纽约周二 00:00 至周五收盘（周一当天区间未定，周末流动性枯竭）。'],
      b2: ['2. 短中线固定个人值守窗', '固定在你精力充沛、能盯完 5m/15m/1H 收盘并挂好止盈止损的时段；熬夜半梦半醒期严禁开短线。'],
      b3: ['3. 长线何时出手', '长线只看 UTC 4H 收盘（每 4 小时）与 12H 收盘（北京时间 08:00 / 20:00），确认后入场并持有数天。'],
      b4: ['4. 严禁时段', '严禁 1m 超短线全天候刷单；严禁上一笔止损后的 30 分钟情绪窗口内开新单。'],
      source: '实证报告：exp-spike-v128-entry-clock-long-20260923-v1',
      link: '#stage-scenarios',
      linkText: '查看时段与挂单对照表 ↓',
      breadcrumb: 'Root ➔ 03 候选模型与时段 ➔ 🕒 短线固定什么时段 · 长线何时做',
      note: '把“找几点钟必赚”改为“只在事件触发 + 收盘确认 + 头脑清醒三者同时满足时出手”。'
    },
    b3_slots: {
      chain: ['root', 'b3', 'b3_slots'],
      leafParent: 'b3_slots',
      tone: 'profit',
      badge: '第 3 层 · 6 大候选模型插槽总览',
      metric: '全部预留 ≥100 例历史样本库入口',
      title: '🧩 6 大候选模型插槽（待筛选定稿）与前端在跑策略盘点',
      desc: '我们将候选模型归纳为 6 个标准插槽，并在下方表格中对前端所有模拟盘（live-wick、breadth-ema20、live-cloud、spike_alert 等）完成分级。',
      b1: ['1. 高胜率收回组 (槽 02 / 05 / 06)', 'MODEL-02 周一 1.618/0.618 收回（1,000/645/400笔）、MODEL-05 下轨宽度（398次）、MODEL-06 月首周上轨空。'],
      b2: ['2. 高盈亏比趋势组 (槽 03 / 04)', 'MODEL-04 12H 云带 × 1.618（1,569笔，盈亏比 2.6–3.0）、MODEL-03 1H/4H 趋势线真突破（1,402笔）。'],
      b3: ['3. 待人工校准组 (槽 01)', 'MODEL-01 5m/15m 均线密集顺势回踩 + 多周期勾叉（需结合 100+ 人工正反例剔除追高磨损）。'],
      b4: ['4. 前端重点监控三主线', '★ live-wick6x3 / 6x3mid（400笔 DD 19.3%） · ★ breadth-ema20（2026 DD 6.6%） · ★ live-cloud-v17。'],
      source: '对应第 03 章：6 大模型卡片与前端在跑策略盘点表',
      link: '#stage-models',
      linkText: '去第 03 章逐个查看模型卡 ↓',
      breadcrumb: 'Root ➔ 03 候选模型与时段 ➔ 🧩 6 大候选模型插槽（待筛选定稿）',
      note: '点击下方小卡片或滚动到第 03 章，即可按“大样本候选 / 事件观察 / 待校准”筛选查看。'
    },
    b4: {
      chain: ['root', 'b4', 'b4_lev'],
      leafParent: 'b4_lev',
      tone: 'profit',
      badge: '分支 04 · 挂单、仓位与高低杠杆',
      metric: '以损定仓 · 严禁高盈亏比长线叠高杠杆',
      title: '04 挂单、仓位与杠杆：挂在哪？何时高配 vs 低配？',
      desc: '解决“挂单总被扫损”和“看对大方向却死在半路强平”两大核心痛点。',
      b1: ['1. 入场为什么不左侧盲挂窄损', '5m 触 1.618 左侧盲挂 + 针尖止损在 6h 内有 76%–81% 被扫损；必须等收盘确认或配合理宽损。'],
      b2: ['2. 止盈为什么必须预埋限价挂单', '限价 Maker 费率 0.02% vs 市价 Taker 0.05%，单边省 3bp，防止毛赚单被手续费吃成净亏。'],
      b3: ['3. 高盈亏比长线 = 低杠杆 (1x–1.5x)', '长线模型胜率仅 22%–34%，连亏 10 笔是常态，只有低倍宽损才能活到 10R 大肥尾出现。'],
      b4: ['4. 高胜率短中线 = 分槽隔离 (6份×3x)', '胜率 55%–66% 的收回模型用 6 槽位隔离（单槽占 1/6 净值），历史回撤控制在 19.3%。'],
      source: '对应第 05 章：仓位管理与高低杠杆场景适配矩阵',
      link: '#stage-locks',
      linkText: '查看仓位与杠杆矩阵 ↓',
      breadcrumb: 'Root ➔ 04 挂单、仓位与杠杆',
      note: '先根据失效位定止损距离，再用“单笔可承受亏损 U ÷ 止损距离”算出张数，最后才看杠杆。'
    },
    b4_order: {
      chain: ['root', 'b4', 'b4_order'],
      leafParent: 'b4_order',
      tone: 'profit',
      badge: '挂单位置与执行纪律',
      metric: 'Maker 0.02% vs Taker 0.05% · 266笔毛赚变净亏',
      title: '📍 挂单应该挂在哪？（入场确认 vs 止盈限价 vs 硬止损）',
      desc: '不同订单类型挂在不同位置：入场防穿刺、止盈吃 Maker 省费率、止损用交易所触发单保命。',
      b1: ['1. 入场：右侧收盘确认或回踩结构位', '1.618 反转单等 4H/12H/5m 收盘确认后入场；大趋势已确立后的顺势单，挂在 15m/1H 均线密集带或回踩颈线位。'],
      b2: ['2. 止盈：入场即预埋限价单 (Maker 2bp)', '周一 1.618 浅穿(<1.5%)挂区间中点 EQ；深穿挂近侧周一高低点；区间内挂 0.618(80%仓)；云带首腿挂 +2R。'],
      b3: ['3. 止损：同步挂交易所硬止损单', '4H/12H 周一收回与云带山寨挂 3%（BTC/ETH 1.5%）；趋势破位挂前 11 根 1H 低点；live-wick 挂 -20% 兜底并在 1H 收回后移至 1.618。'],
      b4: ['4. 移动保本禁区', '实证表明月首周 2% 推保本、VIDYA 0.5R 推保本均大幅降低净收益（把大赢家洗下车），不随意提早推保本。'],
      source: '实证来源：exp-alt-month-first-week-be2 / exp-vidya-h-stop-breakeven',
      link: '#stage-scenarios',
      linkText: '查看挂单位置规范表 ↓',
      breadcrumb: 'Root ➔ 04 挂单、仓位与杠杆 ➔ 📍 挂单应该挂在哪？',
      note: '开仓同时没有挂好止损单和第一目标限价止盈单，视为违规裸奔。'
    },
    b4_lev: {
      chain: ['root', 'b4', 'b4_lev'],
      leafParent: 'b4_lev',
      tone: 'blue',
      badge: '高低杠杆与盈亏比适配法则',
      metric: '破除“高盈亏比+高杠杆”爆仓误区',
      title: '⚖️ 什么时候适合高盈亏比长线？什么时候分槽？什么时候低配？',
      desc: '盈亏比和胜率天然跷跷板。把高杠杆加在低胜率的高盈亏比长线模型上，数学上必死无疑；必须按模型统计分布反着配！',
      b1: ['1. 高盈亏比长线 (12H云带/4H破位) ➔ 低杠杆 1x–1.5x', '胜率 22%–34%、盈亏比 2.6–5.8：1.5x 下历史回撤已达 31%–39%，必须低杠杆宽止损才能熬过连亏拿到长尾。'],
      b2: ['2. 高胜率收回 (live-wick / 4H·12H收回) ➔ 6份×3x 分槽', '胜率 54%–66%、盈亏比 ~1.0–1.2：分成 6 份独立保证金槽位（3倍），全期最大回撤仅 19.3%（若改 3份×3倍回撤即飙至 36.6%）。'],
      b3: ['3. 全市场共振 (breadth-ema20) ➔ 1x–2x 组合袖套', 'BTC 袖套 + 分散山寨篮子对冲单币极端风险，2026 年实盘资金费口径回撤仅 6.59%。'],
      b4: ['4. 什么时候必须低配 (0.5R) 或空仓？', '① 刚连亏 2 笔后的恢复首单；② 高周期背景与小周期冲突；③ 严禁亏后翻倍（4 轮马丁倍投实验证实全部最差）。'],
      source: '实证来源：exp-monday-limit-close-survivor-paths / p1_goal_martingale_path_r4',
      link: '#stage-locks',
      linkText: '定位至第 05 章仓位杠杆矩阵 ↓',
      breadcrumb: 'Root ➔ 04 挂单、仓位与杠杆 ➔ ⚖️ 何时高盈亏比长线 vs 高胜率分槽',
      note: '永远用“单笔最大允许亏损 U ÷ 止损幅度”决定头寸规模，彻底告别 50x–100x 满仓赌命。'
    },
    b5: {
      chain: ['root', 'b5', 'b5_win'],
      leafParent: 'b5_win',
      tone: 'profit',
      badge: '分支 05 · 账本镜子与心智闭环',
      metric: '6,635 笔真实 OKX 交割全量剖析',
      title: '05 账本镜子与心智闭环：看清自己什么单子赚、什么单子亏',
      desc: '两年多 6,635 笔真实交割是最诚实的镜子：你的大方向和波段持仓其实赚了 +2.09 万 U，亏损全来自手续费、强平、短碎单和亏后 30m 报复重开。',
      b1: ['1. 真正赚钱的舒适区', '持仓 ≥1h 的顺势/收回波段单累计净赚 +20,887.51U；全样本价差毛利 +12,341.54U。'],
      b2: ['2. 四大失血黑洞', '手续费 -35,478.75U · 260笔强平 -16,157.01U · ≤15m碎单 -24,530.80U · 亏后≤30m重开 -6,993.38U。'],
      b3: ['3. 四条物理防亏死锁', '防大赚反手 · 限日内手数(1–3笔) · 禁左侧摸顶抄底 · 逐仓硬止损。'],
      b4: ['4. 思维模式转变练习', '盘前定界 → 下单前三问 → 盘后遮住盈亏按过程盲审，联动 /timeline/ 七个小目标。'],
      source: '对应第 04–06 章：账本镜子、四条死锁与心智闭环',
      link: '#stage-mirror',
      linkText: '查看 6,635 笔账本镜子 ↓',
      breadcrumb: 'Root ➔ 05 账本镜子与心智闭环',
      note: '只要砍掉“≤15m 碎单 + 亏后 30m 重开 + 不设止损强平”，你原有的波段能力本身就是净盈利的。'
    },
    b5_win: {
      chain: ['root', 'b5', 'b5_win'],
      leafParent: 'b5_win',
      tone: 'profit',
      badge: '真实交割正样本画像',
      metric: '持仓 ≥1h 净赚 +20,887.51U · 毛利 +12,341.54U',
      title: '💎 账本镜子：我们在什么单子上真能赚大钱？',
      desc: '从 2024-09 至 2026-11 的 6,635 笔真实持仓周期证明，你完全具备看对大级别结构并拿住跨日大行情的能力。',
      b1: ['1. 持仓 ≥1h（尤其 4–24h 与 >3d）', '持仓 ≥1h 波段合计净赚 +20,887.51U；跨日大波段单笔幅度足以轻松覆盖 2bp/5bp 手续费。'],
      b2: ['2. 真实代表大赢家', '2026-06-06 结算的 BTC 空单持仓 21 天净赚 +29,002.99U；2025-10-11 结算的 BTC 空单持仓 3 天净赚 +4,915.00U。'],
      b3: ['3. 低频克制日 (1–3 笔/日)', '只在看懂的高周期关键位出手 1–3 笔时，日胜率与净收益远高于高频交易日。'],
      b4: ['4. 顺势与右侧收回', '近 14 天顺势做空胜率与净利显著为正，而逆势抄底做多贡献了主要强平。'],
      source: '可点击下方第 04 章典型现场胶囊直达当日 K 线复盘台',
      link: '#stage-mirror',
      linkText: '查看盈利正样本与时长表 ↓',
      breadcrumb: 'Root ➔ 05 账本镜子与心智 ➔ 💎 什么单子真赚钱（≥1h 波段 +20,888U）',
      note: '把交易频率降下来、持仓周期拉长到 1H/4H/12H 结构级别，你就站在了自己的盈利舒适区。'
    },
    b5_loss: {
      chain: ['root', 'b5', 'b5_loss'],
      leafParent: 'b5_loss',
      tone: 'loss',
      badge: '真实交割亏损死穴解剖',
      metric: '手续费 -3.55万U · 强平 -1.62万U · 碎单 -2.45万U',
      title: '🩸 账本镜子：什么单子在无休止吞噬本金？',
      desc: '把 6,635 笔交割拆开看，所有大亏都高度集中在以下 4 种完全可以通过规则死锁砍掉的错误行为：',
      b1: ['1. ≤15m 短碎单高频刷单 (-24,530.80U)', '持仓 ≤15m 的短单被手续费（总计 -35,478.75U，266 笔毛赚变净亏）和点差反复凌迟。'],
      b2: ['2. 高倍无硬止损导致强平 (-16,157.01U)', '260 笔强平吃掉 1.62 万 U；单次扛单爆仓就把十几笔正常止盈全部归零。'],
      b3: ['3. 止损后 ≤30m 同向报复重开 (-6,993.38U)', '刚亏完立刻在同币同方向重开 694 笔，胜率仅 27.0%（如 2026-06-05 13:56 亏后 14:06 重开再亏 -2,773U）。'],
      b4: ['4. 同方向多币叠加与大赚反手', '2026-06-04 晚 ETH 多与 BTC 多相隔 8 秒同开合亏 -13,300U；大赚平仓后反手抄底屡次重伤。'],
      source: '实证来源：第 04 章账本镜子与 K 线复盘归档',
      link: '#stage-mirror',
      linkText: '查看失血单解剖与复盘链接 ↓',
      breadcrumb: 'Root ➔ 05 账本镜子与心智 ➔ 🩸 什么单子必亏钱（四大失血源）',
      note: '每次手痒想开 5m 碎单或止损后想立刻重开时，先看一眼这四个真实亏损数字。'
    },
    b5_mind: {
      chain: ['root', 'b5', 'b5_mind'],
      leafParent: 'b5_mind',
      tone: 'blue',
      badge: '心智模式转变闭环',
      metric: '联动 /timeline/ 7 个阶段 · 40+ 练习情境',
      title: '🧭 如何实践思维模式的转变：从“以赚钱为目标”到“以做正确的事为目标”',
      desc: '单笔赚亏有运气成分，但“有没有等收盘、有没有算合并风险、有没有挂硬止损”100% 由你自己决定。',
      b1: ['1. 盘前定界', '开盘前只选今天练的一个动作（如“下跌里等小级别转强”或“条件未齐安心空仓”）。'],
      b2: ['2. 盘中下单前三问', '① 有什么独立新依据？② 扣完开平成本净空间够吗？③ 算上已有持仓错了共赔多少 U？'],
      b3: ['3. 盘后遮住盈亏盲审', '把按计划执行的止损评为“正确执行”；把提前抢跑碰巧赚到的钱评为“规则偏离”。'],
      b4: ['4. 每次只改一个失守点', '回看本周最容易抢跑或追单的那个瞬间，定一条下周可核对的替代动作。'],
      source: '对应第 06 章及 /timeline/ 正确行动手册',
      link: '#stage-mindset',
      linkText: '进入第 06 章心智闭环 ↓',
      breadcrumb: 'Root ➔ 05 账本镜子与心智 ➔ 🧭 四条防亏死锁 & 做正确的事闭环',
      note: '当你不再用单日盈亏考核自己，而是考核“今天是否 100% 遵守了决策树”，稳定盈利才会自然发生。'
    }
  };

  const stage = document.getElementById('mm-stage');
  const svg = document.getElementById('mm-links-svg');
  const treeScroll = document.getElementById('mm-tree-view');
  const wizardView = document.getElementById('mm-wizard-view');
  const leafCard = document.getElementById('mm-leaf-card');
  const slotsMini = document.getElementById('mm-slots-mini');

  let currentActiveId = 'b2_fake';

  function isVisible(el) {
    return Boolean(el && !el.hidden && el.offsetParent !== null);
  }

  function applyNodeSelection(nodeId) {
    const spec = NODE_SPECS[nodeId] || NODE_SPECS.b2_fake;
    currentActiveId = nodeId in NODE_SPECS ? nodeId : 'b2_fake';

    // Ensure the selected branch group is expanded
    const branchId = spec.chain[1];
    if (branchId) {
      const grp = document.querySelector(`[data-branch-group="${branchId}"]`);
      if (grp && grp.hidden) {
        grp.hidden = false;
        const btn = document.querySelector(`[data-toggle-branch="${branchId}"]`);
        if (btn) btn.textContent = '▾';
      }
    }

    // Highlight nodes along the active chain
    const allNodes = [...document.querySelectorAll('#mm-stage .mm-node')];
    for (const node of allNodes) {
      const nid = node.getAttribute('data-node-id') || '';
      const inChain = spec.chain.includes(nid);
      const isLast = spec.chain[spec.chain.length - 1] === nid;
      node.classList.toggle('is-active-path', inChain && !isLast);
      node.classList.toggle('is-active-target', isLast && spec.tone !== 'loss');
      node.classList.toggle('is-active-danger', isLast && spec.tone === 'loss');
    }

    // Update Col 3 Leaf Card
    if (leafCard) {
      leafCard.setAttribute('data-parent', spec.leafParent);
      leafCard.classList.toggle('is-loss-leaf', spec.tone === 'loss');
      leafCard.classList.toggle('is-blue-leaf', spec.tone === 'blue');
      const badgeEl = document.getElementById('mm-leaf-badge');
      if (badgeEl) {
        badgeEl.textContent = spec.badge;
        badgeEl.className = 'chip ' + (spec.tone === 'loss' ? 'chip-loss' : spec.tone === 'blue' ? 'chip-blue' : 'chip-profit');
      }
      const setTxt = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val;
      };
      setTxt('mm-leaf-metric', spec.metric);
      setTxt('mm-leaf-title', spec.title);
      setTxt('mm-leaf-desc', spec.desc);
      setTxt('mm-leaf-b1-title', spec.b1[0]);
      setTxt('mm-leaf-b1-text', spec.b1[1]);
      setTxt('mm-leaf-b2-title', spec.b2[0]);
      setTxt('mm-leaf-b2-text', spec.b2[1]);
      setTxt('mm-leaf-b3-title', spec.b3[0]);
      setTxt('mm-leaf-b3-text', spec.b3[1]);
      setTxt('mm-leaf-b4-title', spec.b4[0]);
      setTxt('mm-leaf-b4-text', spec.b4[1]);
      setTxt('mm-leaf-source', spec.source);
      const linkEl = document.getElementById('mm-leaf-link');
      if (linkEl) {
        linkEl.setAttribute('href', spec.link);
        linkEl.textContent = spec.linkText;
      }
    }

    // Update bottom Inspector Bar
    const pathEl = document.getElementById('mm-insp-path');
    const noteEl = document.getElementById('mm-insp-note');
    const jumpEl = document.getElementById('mm-insp-jump');
    if (pathEl) pathEl.textContent = spec.breadcrumb;
    if (noteEl) noteEl.textContent = spec.note;
    if (jumpEl) jumpEl.setAttribute('href', spec.link);

    // Sync quick focus pills
    for (const pill of document.querySelectorAll('[data-mm-focus]')) {
      pill.classList.toggle('is-active', pill.getAttribute('data-mm-focus') === currentActiveId);
    }

    requestAnimationFrame(drawMindmapLinks);
  }

  function drawMindmapLinks() {
    if (!stage || !svg || !isVisible(treeScroll)) return;
    const stageRect = stage.getBoundingClientRect();
    if (stageRect.width < 10 || stageRect.height < 10) return;

    svg.setAttribute('viewBox', `0 0 ${Math.round(stageRect.width)} ${Math.round(stageRect.height)}`);
    const spec = NODE_SPECS[currentActiveId] || NODE_SPECS.b2_fake;
    const activeSet = new Set(spec.chain);
    const orient = treeScroll.getAttribute('data-orient') || 'vertical';
    const paths = [];

    const addVerticalCurve = (parentEl, childEl, cls) => {
      if (!isVisible(parentEl) || !isVisible(childEl)) return;
      const pRect = parentEl.getBoundingClientRect();
      const cRect = childEl.getBoundingClientRect();
      const x1 = pRect.left + pRect.width / 2 - stageRect.left;
      const y1 = pRect.bottom - stageRect.top;
      const x2 = cRect.left + cRect.width / 2 - stageRect.left;
      const y2 = cRect.top - stageRect.top;
      const dy = Math.max(14, Math.abs(y2 - y1) * 0.48);
      const d = `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${x1.toFixed(1)} ${(y1 + dy).toFixed(1)}, ${x2.toFixed(1)} ${(y2 - dy).toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
      paths.push(`<path class="${cls}" d="${d}"/>`);
    };

    if (orient !== 'horizontal') {
      // Top-to-Bottom Vertical Tree Links
      const rootNode = stage.querySelector('[data-node-id="root"]');
      const branchIds = ['b1', 'b2', 'b3', 'b4', 'b5'];

      // 1) Layer 0 (Root) -> Layer 1 (5 primary branches)
      for (const bId of branchIds) {
        const bNode = stage.querySelector(`[data-node-id="${bId}"]`);
        if (!rootNode || !bNode) continue;
        let cls = 'mm-link';
        if (activeSet.has(bId)) {
          const isTarget = spec.chain[spec.chain.length - 1] === bId;
          cls += isTarget ? (spec.tone === 'loss' ? ' is-danger' : ' is-target') : ' is-active';
        }
        addVerticalCurve(rootNode, bNode, cls);

        // 2) Layer 1 (Primary branch) -> Layer 2 (Corresponding vertical sub-branch group)
        const grp = stage.querySelector(`[data-branch-group="${bId}"]`);
        if (grp && isVisible(grp)) {
          let gCls = 'mm-link';
          if (activeSet.has(bId)) {
            gCls += spec.tone === 'loss' ? ' is-danger' : ' is-active';
          }
          addVerticalCurve(bNode, grp, gCls);
        }
      }

      // 3) Layer 2 (Active sub-node or fallback primary branch) -> Layer 3 (Leaf execution card & 6 slots card)
      if (leafCard && isVisible(leafCard)) {
        let leafParentEl = stage.querySelector(`[data-node-id="${spec.leafParent}"]`);
        if (!isVisible(leafParentEl)) {
          const fallbackBranch = spec.chain[1] || 'root';
          leafParentEl = stage.querySelector(`[data-node-id="${fallbackBranch}"]`);
        }
        if (leafParentEl) {
          const lCls = 'mm-link ' + (spec.tone === 'loss' ? 'is-danger' : 'is-target');
          addVerticalCurve(leafParentEl, leafCard, lCls);
        }
      }

      if (slotsMini && isVisible(slotsMini)) {
        let slotsParentEl = stage.querySelector('[data-node-id="b3_slots"]');
        if (!isVisible(slotsParentEl)) {
          slotsParentEl = stage.querySelector('[data-node-id="b3"]');
        }
        if (slotsParentEl) {
          const sCls = 'mm-link' + (activeSet.has('b3_slots') || activeSet.has('b3') ? ' is-active' : '');
          addVerticalCurve(slotsParentEl, slotsMini, sCls);
        }
      }
    } else {
      // Left-to-Right Horizontal Tree Links
      const children = [...stage.querySelectorAll('[data-parent]')];
      for (const child of children) {
        if (!isVisible(child)) continue;
        const parentId = child.getAttribute('data-parent') || '';
        const parent = stage.querySelector(`[data-node-id="${parentId}"]`);
        if (!parent || !isVisible(parent)) continue;

        const pRect = parent.getBoundingClientRect();
        const cRect = child.getBoundingClientRect();
        const x1 = pRect.right - stageRect.left;
        const y1 = pRect.top + pRect.height / 2 - stageRect.top;
        const x2 = cRect.left - stageRect.left;
        const y2 = cRect.top + cRect.height / 2 - stageRect.top;
        const dx = Math.max(18, (x2 - x1) * 0.48);
        const d = `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${y1.toFixed(1)}, ${(x2 - dx).toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;

        const childId = child.getAttribute('data-node-id') || child.id;
        let cls = 'mm-link';
        if (child === leafCard) {
          cls += spec.tone === 'loss' ? ' is-danger' : ' is-target';
        } else if (activeSet.has(parentId) && activeSet.has(childId)) {
          const isLastEdge = spec.chain[spec.chain.length - 1] === childId;
          cls += isLastEdge ? (spec.tone === 'loss' ? ' is-danger' : ' is-target') : ' is-active';
        }
        paths.push(`<path class="${cls}" d="${d}"/>`);
      }
    }
    svg.innerHTML = paths.join('');
  }

  // Bind click & keyboard events on all tree nodes
  for (const node of document.querySelectorAll('#mm-stage .mm-node')) {
    node.addEventListener('click', (e) => {
      if (e.target.closest('[data-toggle-branch]')) return;
      const nid = node.getAttribute('data-node-id');
      if (nid) applyNodeSelection(nid);
    });
    node.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        const nid = node.getAttribute('data-node-id');
        if (nid) applyNodeSelection(nid);
      }
    });
  }

  // Bind branch collapse / expand buttons (▾ / ▸)
  for (const btn of document.querySelectorAll('[data-toggle-branch]')) {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const bId = btn.getAttribute('data-toggle-branch');
      const grp = document.querySelector(`[data-branch-group="${bId}"]`);
      if (!grp) return;
      grp.hidden = !grp.hidden;
      btn.textContent = grp.hidden ? '▸' : '▾';
      requestAnimationFrame(drawMindmapLinks);
    });
  }

  // Bind orientation control buttons (vertical top-down vs horizontal left-to-right)
  const orientBtns = [...document.querySelectorAll('[data-mm-orient]')];
  const orientBar = document.getElementById('mm-orient-controls');
  for (const btn of orientBtns) {
    btn.addEventListener('click', () => {
      const orient = btn.getAttribute('data-mm-orient') || 'vertical';
      if (treeScroll) treeScroll.setAttribute('data-orient', orient);
      for (const b of orientBtns) {
        const active = b === btn;
        b.classList.toggle('is-active', active);
        b.setAttribute('aria-pressed', String(active));
      }
      requestAnimationFrame(drawMindmapLinks);
    });
  }

  // Bind depth control buttons (2层 / 3层 / 4层)
  const depthBtns = [...document.querySelectorAll('[data-mm-depth]')];
  for (const btn of depthBtns) {
    btn.addEventListener('click', () => {
      const d = btn.getAttribute('data-mm-depth') || '4';
      if (treeScroll) treeScroll.setAttribute('data-depth', d);
      for (const b of depthBtns) b.classList.toggle('is-active', b === btn);
      if (d !== '2') {
        for (const grp of document.querySelectorAll('[data-branch-group]')) grp.hidden = false;
        for (const tBtn of document.querySelectorAll('[data-toggle-branch]')) tBtn.textContent = '▾';
      }
      requestAnimationFrame(drawMindmapLinks);
    });
  }

  // Reset button
  document.getElementById('mm-reset-btn')?.addEventListener('click', () => {
    if (treeScroll) {
      treeScroll.setAttribute('data-depth', '4');
      treeScroll.setAttribute('data-orient', 'vertical');
    }
    for (const b of depthBtns) b.classList.toggle('is-active', b.getAttribute('data-mm-depth') === '4');
    for (const b of orientBtns) {
      const isVert = b.getAttribute('data-mm-orient') === 'vertical';
      b.classList.toggle('is-active', isVert);
      b.setAttribute('aria-pressed', String(isVert));
    }
    for (const grp of document.querySelectorAll('[data-branch-group]')) grp.hidden = false;
    for (const tBtn of document.querySelectorAll('[data-toggle-branch]')) tBtn.textContent = '▾';
    applyNodeSelection('b2_fake');
  });

  // Quick focus pills
  for (const pill of document.querySelectorAll('[data-mm-focus]')) {
    pill.addEventListener('click', () => {
      const target = pill.getAttribute('data-mm-focus');
      if (target) applyNodeSelection(target);
    });
  }

  // Mini 6 model slot chips in Col 3
  const slotChips = [...document.querySelectorAll('.mm-slot-chip')];
  for (const chip of slotChips) {
    chip.addEventListener('click', () => {
      for (const c of slotChips) c.classList.toggle('is-selected', c === chip);
      const nodeTarget = chip.getAttribute('data-select-node');
      const scrollTarget = chip.getAttribute('data-scroll-to');
      if (nodeTarget) applyNodeSelection(nodeTarget);
      if (scrollTarget) {
        document.querySelector(scrollTarget)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  }

  // View Switcher: Mindmap Tree vs Step-by-Step Decision Wizard
  const viewTabs = [...document.querySelectorAll('[data-mm-view]')];
  const depthBar = document.getElementById('mm-depth-controls');
  for (const tab of viewTabs) {
    tab.addEventListener('click', () => {
      const mode = tab.getAttribute('data-mm-view');
      for (const t of viewTabs) {
        const active = t === tab;
        t.classList.toggle('is-active', active);
        t.setAttribute('aria-selected', String(active));
      }
      const showWizard = mode === 'wizard';
      if (treeScroll) treeScroll.hidden = showWizard;
      if (wizardView) wizardView.hidden = !showWizard;
      if (depthBar) depthBar.hidden = showWizard;
      if (orientBar) orientBar.hidden = showWizard;
      if (!showWizard) requestAnimationFrame(drawMindmapLinks);
    });
  }

  /* ==========================================================================
     Interactive Step-by-Step Decision Wizard Engine
     ========================================================================== */
  const wizState = { '1': 'ok', '2': 'fake', '3': 'high_wr' };

  function updateWizardVerdict() {
    const box = document.getElementById('wiz-verdict-box');
    const badge = document.getElementById('wiz-verdict-badge');
    const pathTxt = document.getElementById('wiz-verdict-path');
    const title = document.getElementById('wiz-verdict-title');
    const summary = document.getElementById('wiz-verdict-summary');
    if (!box || !badge || !pathTxt || !title || !summary) return;

    if (wizState['1'] === 'veto') {
      box.classList.add('is-veto');
      badge.className = 'chip chip-loss';
      badge.textContent = '❌ 决策树一级熔断 · 严禁开仓';
      pathTxt.textContent = '树路径：Root ➔ 01 盘前门禁 ➔ ❌ 情绪/频次熔断锁屏';
      title.textContent = '触发锁 01 / 锁 02：立即停止看盘，强制空仓锁屏 60 分钟';
      summary.innerHTML = '<b>原因</b>：历史 694 笔亏后 ≤30m 重开净亏 -6,993U，大赚后反手抄底屡次造成最大回撤。此时任何图形都不许做，核实无挂单后立即离开屏幕。';
      applyNodeSelection('b1_lock');
      return;
    }

    if (wizState['2'] === 'idle') {
      box.classList.add('is-veto');
      badge.className = 'chip chip-loss';
      badge.textContent = '🛑 决策树二级拦截 · 没行情空仓等待';
      pathTxt.textContent = '树路径：Root ➔ 01 放行 ➔ 02 没行情·低波死水';
      title.textContent = '触发场景 04：100% 空仓离屏，严禁在 1m/5m 刷单送手续费';
      summary.innerHTML = '<b>应该等什么</b>：① 等纽约周一完整区间走完；② 等价格触及 1.618 外沿或 4H 压力线；③ 等 <code>spike_alert</code> 全局报警或 4H/12H 收盘。设好提醒后关掉小周期图。';
      applyNodeSelection('b2_idle');
      return;
    }

    box.classList.remove('is-veto');
    badge.className = 'chip chip-profit';
    badge.textContent = '✅ 决策树放行 · 生成执行契约';

    if (wizState['2'] === 'panic') {
      pathTxt.textContent = '树路径：Root ➔ 01 放行 ➔ 02 极端恐慌共振 ➔ MODEL-05 / MODEL-02';
      title.textContent = '匹配模型插槽：MODEL-05（全市场下轨宽度 breadth-ema20）& MODEL-02';
      summary.innerHTML = '<b>执行指令</b>：严禁在暴跌第一根 K 线盲接飞刀！等等待期无新币破位且 ≥75% 触轨币收回下轨（或 5m/1H 收回确认）后，按 1x–2x 组合袖套或 6份×3倍分槽入场。';
      applyNodeSelection('b2_panic');
    } else if (wizState['2'] === 'fake') {
      pathTxt.textContent = '树路径：Root ➔ 01 放行 ➔ 02 周一区间假突破 ➔ MODEL-02 / MODEL-06';
      title.textContent = '匹配模型插槽：MODEL-02（周一 1.618 区间收回与 0.618 适配）';
      summary.innerHTML = '<b>执行指令</b>：等 4H/12H 收盘收回 1.618 内侧（配固定 3% 硬止损），或按 <code>live-wick6x3</code> 在 5m 收盘评分≥0.5 且穿幅&lt;30% 时进场（6份×3倍分槽，下一根 1H 收回移损至 1.618）。<b>挂单位置</b>：入场即在近侧边界 / 浅穿中点 EQ / 0.618 预埋 Maker(2bp) 限价止盈单。';
      applyNodeSelection('b2_fake');
    } else {
      if (wizState['3'] === 'ma_pullback') {
        pathTxt.textContent = '树路径：Root ➔ 01 放行 ➔ 02 单边趋势 ➔ 03 小周期回踩勾叉 (MODEL-01)';
        title.textContent = '匹配模型插槽：MODEL-01（5m / 15m 均线密集顺势回踩 + Stoch 勾叉）';
        summary.innerHTML = '<b>执行指令</b>：确认 1H/4H 均线同向排列，等 15m/5m 密集发散后首次回踩不破前低 + <code>Stoch(5,3,3)</code> 超卖绿勾/超买红叉收盘入场；回踩结构外沿硬止损，拉开 1R 推保本，1H 用 2ATR 追踪。';
      } else {
        pathTxt.textContent = '树路径：Root ➔ 01 放行 ➔ 02 单边趋势 ➔ 03 高盈亏比长线 (MODEL-04 / 03)';
        title.textContent = '匹配模型插槽：MODEL-04（12H EMA 云带波段）& MODEL-03（1H/4H 趋势线真突破）';
        summary.innerHTML = '<b>执行指令</b>：高盈亏比长线胜率约 27%–34%，<b>必须配 1x–1.5x 低倍宽损</b>（BTC/ETH 1.5% 损、山寨 3% 损或前 11 根 1H 低点损）；首 12H 挂 2R 限价止盈分批，余仓沿 12H/1H 云带反穿退出，严禁摸顶做空。';
      }
      applyNodeSelection('b2_trend');
    }
  }

  for (const opt of document.querySelectorAll('[data-wiz-step]')) {
    opt.addEventListener('click', () => {
      const step = opt.getAttribute('data-wiz-step');
      const val = opt.getAttribute('data-wiz-val');
      if (!step || !val) return;
      wizState[step] = val;
      for (const sibling of document.querySelectorAll(`[data-wiz-step="${step}"]`)) {
        sibling.classList.toggle('is-chosen', sibling === opt);
      }
      updateWizardVerdict();
    });
  }

  document.getElementById('wiz-reset-btn')?.addEventListener('click', () => {
    wizState['1'] = 'ok';
    wizState['2'] = 'fake';
    wizState['3'] = 'high_wr';
    for (const [s, v] of Object.entries(wizState)) {
      for (const btn of document.querySelectorAll(`[data-wiz-step="${s}"]`)) {
        btn.classList.toggle('is-chosen', btn.getAttribute('data-wiz-val') === v);
      }
    }
    updateWizardVerdict();
  });

  /* ==========================================================================
     Candidate Model Cards Filter & Scroll Spy Index
     ========================================================================== */
  const filterButtons = [...document.querySelectorAll('[data-model-filter]')];
  const modelCards = [...document.querySelectorAll('#candidate-model-list [data-model-cat]')];
  if (filterButtons.length && modelCards.length) {
    for (const btn of filterButtons) {
      btn.addEventListener('click', () => {
        const target = btn.getAttribute('data-model-filter') || 'all';
        for (const item of filterButtons) {
          const active = item === btn;
          item.classList.toggle('is-active', active);
          item.setAttribute('aria-pressed', String(active));
        }
        for (const card of modelCards) {
          const cat = card.getAttribute('data-model-cat') || '';
          card.hidden = target !== 'all' && cat !== target;
        }
        requestAnimationFrame(updateIndex);
      });
    }
  }

  const stages = [...document.querySelectorAll('.chapter')];
  const index = document.getElementById('stage-nav');
  const links = index ? [...index.querySelectorAll('a')] : [];
  const compactQuery = matchMedia('(max-width: 860px)');
  let indicator = null;
  if (index) {
    indicator = document.createElement('li');
    indicator.className = 'stage-indicator';
    indicator.setAttribute('aria-hidden', 'true');
    index.prepend(indicator);
  }

  let activeStage;
  function positionIndicator() {
    if (!index || !indicator) return;
    const link = links.find(item => item.getAttribute('aria-current') === 'location');
    if (!link) return;
    const left = link.offsetLeft - index.scrollLeft;
    const top = link.offsetTop;
    index.style.setProperty('--stage-x', `${left}px`);
    index.style.setProperty('--stage-y', `${top}px`);
    index.style.setProperty('--stage-w', `${link.offsetWidth}px`);
    index.style.setProperty('--stage-h', `${link.offsetHeight}px`);
  }

  function updateIndex() {
    if (!stages.length || !index) return;
    const compact = compactQuery.matches;
    const scrollMargin = Number.parseFloat(getComputedStyle(stages[0]).scrollMarginTop);
    const readingLine = compact
      ? Math.max(Number.isFinite(scrollMargin) ? scrollMargin : 70, index.offsetHeight + 12)
      : 48;
    let current = stages[0];
    for (const stageEl of stages) {
      if (stageEl.getBoundingClientRect().top > readingLine + 1) break;
      current = stageEl;
    }
    if (window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2) {
      current = stages.at(-1);
    }
    if (activeStage !== current) {
      activeStage = current;
      for (const link of links) {
        if (link.hash !== '#' + current.id) {
          link.removeAttribute('aria-current');
          continue;
        }
        link.setAttribute('aria-current', 'location');
        if (compact) {
          const visible = index.getBoundingClientRect();
          const tab = link.getBoundingClientRect();
          if (tab.right > visible.right) index.scrollLeft += tab.right - visible.right;
          if (tab.left < visible.left) index.scrollLeft -= visible.left - tab.left;
        }
      }
    }
    positionIndicator();
  }

  window.addEventListener('scroll', updateIndex, { passive: true });
  window.addEventListener('resize', () => {
    positionIndicator();
    drawMindmapLinks();
  }, { passive: true });
  index?.addEventListener('scroll', positionIndicator, { passive: true });
  treeScroll?.addEventListener('scroll', drawMindmapLinks, { passive: true });

  updateIndex();
  requestAnimationFrame(drawMindmapLinks);
})();
