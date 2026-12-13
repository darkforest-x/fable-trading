# 标注和训练集

先查[阶段门](../../ROADMAP.md)与 [Local Signal V2](../protocol/local_signal_v2.md)。合成、重建和训练前逐项核对。

1. 区分核心、启动、事后确认。逐样本联结原 Label Studio 坐标、Owner 方向与首末 K 线。启动前一根按图编号确定，禁止统一平移或凭目测二次重框。认可协议、动态重裁都不能代替逐框确认。
2. 核对窗口右端、均线预热、归一化和纵轴。未来审核图独立目录及 manifest，禁止 labels，生成前后核对训练图 SHA。训练画面的密度、颜色、缩放、分辨率和目标位置对齐实际输入。fliplr/flipud/mosaic/mixup/hsv 全关。
3. 同事件的多周期、重叠、重裁和近重复保留事件谱系，不跨训练与验证。按时间切分，分别验证像素、样本集合和 split。记录代码、数据、参数、标签、事件与切分版本。
4. 补有依据的相似反例及边界样本。不得为凑比例缩小金标禁入区、跨币或重复采样。匹配同币同时间块。未来亏损不判负，方向未确认的镜像隔离为 `mirror_unconfirmed`。
5. [20 张合成图](../../analysis/p0_ma_launch_synthetic_preview20_20260921.md)只确认样式，红圈不入输入或标签，均线来自合成 OHLC。资格仍为 false。拟训练须另制无提示输入、确认标签、补反例并独立实测。训练前检查[依赖](engineering.md)。
6. 识别按真实 tip 金标与 tip-smoke，交易按[研究证据](research.md)。不拿自家 val、mAP 或旧 frozen-F1 作生产裁决。旧权重以[盘点](../../analysis/p_model_inventory_20260820.md)和实物为准，pre-v16 仅确认清除两机。
