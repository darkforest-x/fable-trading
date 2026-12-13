# 形态定义、标注与模型准入

先读[阶段门](../../ROADMAP.md)。P0/P1 未通过，不开新训练，不 promote。研究规格沿用 [Local Signal V2](../protocol/local_signal_v2.md)，包括核心根数、确认窗、镜像与确认层级。执行时服从[运行安全](live-trading.md)的因果限制。

## YOLO 训练教训必须延续（Owner 再强调，2026-09-21）

Owner 明确要求记住此前训练的坑。后续讨论合成数据、重建数据集或训练时，先逐项核对以下清单；不能因换模型、增加图片或指标变好就略过。

- **先统一标签语义**：明确检测的是收拢核心、启动还是事后确认；类别、方向、首末 K 线逐样本核对。重裁剪、统一移框、认可一个类别协议，都不等于完成逐样本金标确认；优先复用原始标注坐标。
- **看窗口右端，不能只看长度**：训练输入只能看到约定决策时点；未来确认图与训练图分目录。均线、归一化和纵轴也要受相同时间边界约束。过去缩窗后仍含未来的错误不得重演。
- **数独立事件，不能只数图片**：同一行情的多周期图、重叠窗、重裁剪和近重复必须保留事件谱系，不能分散到训练与验证两侧。按时间切分，并单独核对样本集合与 split；像素哈希相同不代表切分可复现。
- **训练画面要对应实际输入**：检查 K 线密度、均线计算/预热、颜色、分辨率、缩放及目标所在位置；不能靠固定框位置或另一套渲染风格取得表面成绩。fliplr/flipud/mosaic/mixup/hsv 继续全关。旧项目 180 版的教训之一是增强可能破坏时间方向或红绿 K 线语义。
- **反例和边界样本必须有依据**：补充相似但不符合形态的样本，不能只堆漂亮正例；未来亏损不自动意味着形态负例。不能为凑比例侵犯金标保护区，也不能把未确认镜像强行归为正或负。
- **识别验收与交易验收分开**：自家 val/mAP 不能替代真实 tip 金标与 tip-smoke；识别到形态不等于能赚钱。交易结论另按原成本、匹配随机对照及前向验证要求验收，保留失败结果。
- **可复现与单变量纪律继续有效**：先提交 builder，再生成；记录代码、参数、数据、标签、事件与切分版本。保持跨机依赖契约，不以连续换模型或打包调参代替查因；未经证据不能断言所有失败都只因数据集。
- **2026-09-21 合成图的使用边界**：20 张程序合成图只供确认样式，红圈是审核提示，不是模型输入或 YOLO 标签。均线从合成 OHLC 计算；理想正例与技术检查通过都不能证明真实泛化。后续拟训练须另做无提示输入、确认标签、补反例，并在独立真实行情上评估；当前资格仍为 false。见 [原始记录](../../analysis/p0_ma_launch_synthetic_preview20_20260921.md)。

### 标签与金标 —— 谁有资格说这是正例

- **把动态重裁剪当成重标注** → 动态短窗只能修复位置/上下文分布，不能把旧核心proposal变成
  新语义金标。先同时审类别与核心边界，再生成训练图；见
  [经验原文](../learnings/dynamic-recrop-does-not-repair-label-semantics.md)。
- **有原始金标还让Codex二次手画** → 二次视觉重框会引入新的主观边界和宽度锚定。先逐框联结
  原Label Studio坐标与Owner方向裁决，外层只负责重裁，内层从原框中心派生；见
  [经验原文](../learnings/original-gold-geometry-beats-secondary-manual-reboxing.md)。
- **为了正负1:1缩小金标禁入区** → 配对比例是软目标，Owner框保护、同币同时间块和时间隔离是
  硬约束；找不到安全背景就诚实缺样，禁止跨币、复用或靠近金标凑数；见
  [经验原文](../learnings/negative-ratio-must-not-weaken-gold-exclusion.md)。
- **把一批偏右框统一左移** → 每张图的启动首根不同，统一delta只是换一个位置shortcut。先给K线
  编号，逐图把核心右端落在启动前一根，再重渲染新旧框对照；见
  [经验原文](../learnings/per-image-reboxing-needs-indexed-boundaries-not-global-offsets.md)。
- **把人工审核的未来K线混进训练图** → Owner审核可以看更远未来，但训练短窗必须保持逐字节
  不变。审核未来单独目录/manifest，生成前后核对训练图SHA，未来目录禁止labels；见
  [经验原文](../learnings/human-review-future-context-must-be-physically-separated-from-training-input.md)。
- **把未确认的方向镜像强塞进二分类** → 当前只确认空头参考时，多头镜像既不能混作同类正例，
  也不能当空头负例；先隔离为`mirror_unconfirmed`。见
  [经验原文](../learnings/unconfirmed-mirror-is-neither-positive-nor-negative.md)。
- **把协议确认冒充逐样本确认** → Owner认可类别方向不等于确认扩展后的每张图/每个框；确认层级
  必须拆开记录。见[经验原文](../learnings/protocol-confirmation-is-not-sample-confirmation.md)。

## 版本与验收

- 依赖锁、训练机与隔离评估见[工程规范](engineering.md)。训练前先查资格、来源和批准状态，遵守 3060 版本检查。真实 tip 金标和 tip-smoke 与[判断层经济门](../../ROADMAP.md)分别验收。
- 旧说法“pre-v16 权重已三机清除”有误，仅清过两机。以 [权重盘点](../../analysis/p_model_inventory_20260820.md)和[清除记录复核教训](../learnings/purge-records-are-claims-not-facts.md)为准，使用前查实物。
