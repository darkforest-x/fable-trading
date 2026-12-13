# 代码、依赖与交付

## 在同一工作区协作

- 唯一 ACTIVE 交易仓为 `darkforest-x/fable-trading`。`darkforest-one`、`yolo-xx`、`yoyo-trading`、`yoyo-eth` 已回迁，只读归档。不另开 `yoyo-eth-v2`、`yolo-new`、`fable-next` 或临时仓。只在 main 工作。审批与提交边界见[核心规范](../../AGENTS.md)。
- 同步前先看分支、工作区与暂存区，保留他人修改，不在其他会话工作时切换 HEAD。提交前确认 `git branch --show-current` 输出 main。推送明确写 `git push origin HEAD:main`。
- **验收 .gitignore 时不能只看 `git status --short`**。它把未跟踪目录折叠成一行，
  9 万个文件缩成 14 行，泄漏根本看不见。一律用 `-uall` 展开，再加
  `git add --dry-run -A <dir> | wc -l` 看真实会 stage 多少。
  另：目录级排除（`datasets/`）之下所有 `!` 否定规则都是死的，git 不会下降进去；
  忽略规则按体积/扩展名写，别按目录名写。见
  [经验原文](../learnings/directory-level-gitignore-kills-every-negation-below-it.md)。

## 工程约束

- 新 Python 业务实现放 `yoyo/`。四层只通过 `yoyo/contracts/` 与 `yoyo/data/` 共享语义，禁止跨层 import。测试从仓库根运行，确认解析的是本仓 `yoyo`，不能借兄弟仓的路径或 editable 安装通过。
- 代码标准：python3 + pandas/lightgbm/ultralytics，模块级 docstring 说明来源与决策依据
- **契约**（`torch` / `ultralytics` / `numpy` / `pandas`）——Mac、3060、CI 三处同版本，
  改动 = 改跨机契约，改完历史曲线不再可比。锁在 `constraints-ci.txt`。
- **评估用**（cleanlab、aeon 之类）——**装进独立 venv**，见 `requirements-eval.txt`。
  cleanlab 会把 numpy 降到 1.26，直接装进主 venv 就打断了上面那条契约。
  安装任何新库前先 `pip install --dry-run --report -` 看会动哪些版本。
- CI 从 `requirements.txt` 安装并应用 `constraints-ci.txt`。`scripts/train_on_3060.sh` 发现版本不一致即拒绝开训。Mac 负责数据、评估、决策；获准的训练在 3060 上执行。框架和评估环境隔离，详见[回测](backtesting.md)。
- 变更后先跑相关测试。`tests/boundaries/`、`tests/causality/`、`tests/parity/` 与登记契约不可绕开。四仓回迁资产按既有账本逐个校验哈希，保留历史分界的一致性测试，不据此恢复 holdout 审批。Elements SE 可读性按[数据规范](market-data.md)处理。
- 同一语义两套实现结果不一致，先量化并登记，不自己挑一个。两个 ATR 的 warmup 播种差异（bar 14 差 0.109）见[语义清单](../consolidation/DUPLICATE_SEMANTICS.md)第 4 节，原差异保留待 Owner 裁决。

## 规范维护

1. 只改当前职责对应的活文档，先查[地图](../DOC_MAP.md)。新增策略走档案，临时授权写对应计划。勿改历史记录的数字或路径。
2. 核心入口只留跨任务规则、权限底线和显式读取路径。两份入口同步，首行标题可不同。`git config core.hooksPath scripts/hooks` 启用已有 pre-commit。入口与交接各控制在 8 KiB 内，按 UTF-8 字节检查，为其他目录说明留余量。
3. 更新索引和对应场景，运行 `.venv/bin/python -m pytest tests/boundaries/test_authoritative_docs.py -q`。新文件确认可被 Git 跟踪。历史规则或名词的出现不自动恢复已取消的操作限制。
4. 保留 Owner 的主模型与档位。委派只能在明确范围内使用通用角色，明确数据、写入归属、验收和证据，禁止降级或默认继承。旧 Sol 可见线程、GPT-5.6 Luna/Terra 分工、Hermes 与 `quota-aware-delegation` 的旧机制均服从核心规范。
