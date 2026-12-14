# 人员可观察互动 GNN：CPU 训练与评测

本入口复用 `RelationGNN` 两层加权 GCN，预测单视频单窗口内候选人员对的可观察互动二分类。标签规则沿用 [单窗口约定](interaction-window-contract.md)：1 为有证据的相互回应，0 为清晰可观察且经完整检查未见该互动；证据不足或未标注不是负例。输出不表示朋友、同事等社会关系。

**合成数据、合成权重及其指标仅用于验证训练流水线，不作为真实场景准确率或项目验收依据。** 本文没有引入真实视频、ReID、YOLO 训练或自动标注。

## 立即运行：合成小样本闭环

在项目根目录 `D:\桌面\Software Engineering` 的 PowerShell 中运行；当前 `.venv` 已安装 CPU PyTorch 和 PyG，不需要 GPU 或额外依赖。

```powershell
.\.venv\Scripts\python.exe -m ai_pipeline.generate_training_data --output data/training-synthetic/samples.json --seed 42 --groups 15 --windows-per-video 2
.\.venv\Scripts\python.exe -m ai_pipeline.train_gnn --input data/training-synthetic --output-dir data/gnn-training/synthetic-cpu-001 --epochs 60 --seed 42
.\.venv\Scripts\python.exe -m ai_pipeline.evaluate_gnn --input data/training-synthetic --checkpoint data/gnn-training/synthetic-cpu-001/best.pt --output data/gnn-training/synthetic-cpu-001/evaluation.json
```

以上命令已在本机实际执行，产物已经存在。**重新运行时更换生成器的输出文件，以及训练和评测的输出路径**；所有命令拒绝覆盖已有产物。已有数据可以直接用于另一个新训练目录，例如 `synthetic-cpu-002`。`data/` 已被 Git 忽略，样本和权重不提交仓库。

默认生成 15 个独立合成视频组，每组两个 10 秒窗口，每窗口 6 个节点、15 个无向候选对，其中 13 个已标注、1 个证据不足、1 个未标注。已标注候选包含零边权的负例；加载时不会根据边是否存在决定标签或候选。合成特征是人工响应代理值与质量代理值，标签来自人为潜在互动分组，边权也是随机构造，**并非真实测量或标注方法**。这些人工规律容易被模型学习，不能外推至真实场景。

命令输出和 JSON 的 `synthetic=true`、`purpose`、`real_world_acceptance=false` 均保留来源说明。合成权重用于既有推理接口时，每条预测包含 `training_synthetic=true`，仍标记 `uncertain=true`。

## 一段已生成的合成视频

`data/interaction-demo-001/interaction-demo.mp4` 是 10 秒、10 FPS、640×360 的矢量动画，画面全程标有 `SYNTHETIC SAMPLE / NOT REAL FOOTAGE`。Track 1 与 Track 2 在 2.0–5.2 秒内相互挥手；Track 3 独立阅读。配套 `samples.json` 对前一配对标 1、其余两对在清晰可见的完整窗口标 0，并记录可回看的秒数和帧号。它只有一个视频组，可验证加载器及媒体/注释对齐，**不能单独用于当前 train/val/test 训练**：训练至少需要三个相互独立的 `group_id`，每个集合都须有已标注配对。

重新生成到新目录（拒绝覆盖已有输出）：

```powershell
.\.venv\Scripts\python.exe -m ai_pipeline.generate_interaction_video --output-dir data/interaction-demo-002
```

节点四维 `feature_spec` 按同一套逐帧匿名轨迹框计算，列顺序为：窗口平均框中心 x、窗口平均框中心 y、归一化图像空间轨迹总长度、观察帧比例。它们是人工绘制的合成轨迹代理特征，不是模型自动检测结果，也没有从标签字段派生。边权使用项目已有 `cooccurrence-v1` 窗口公式。真实实验须替换为授权视频上的人工复核标签，以及训练和推理一致、预先冻结的真实特征提取规范；不能把这段动画冒充真实采集或人工审核样本。

## 输入文件约定与真实数据替换

`--input` 可以指向一个 JSON 文件，或一个目录。目录模式递归读取全部 `*.json`，因此**输入目录只能放同一版本的样本文件**；报告、切分记录和检查点放在输入目录之外。正式样本默认目录为 `data/training/`，不会自动生成或混入合成样本。

外层是数据集 envelope，各文件必须声明一致的 `dataset_version`、`feature_spec` 和布尔值 `synthetic`。`windows` 中每项沿用原有 `interaction-window-v0.1` 约定，并增加必填 `group_id`。下面仅示范字段结构，不能直接作为真实标签或可训练数据集：

```json
{
  "dataset_version": "authorized-interaction-v1",
  "feature_spec": "reviewed-motion-features-v1",
  "synthetic": false,
  "windows": [
    {
      "schema_version": "interaction-window-v0.1",
      "group_id": "capture-session-01",
      "video_id": "video-anon-01",
      "window_start": 0.0,
      "window_end": 10.0,
      "nodes": [
        {"id": "track-1", "features": [0.6, 0.9]},
        {"id": "track-2", "features": [0.7, 0.8]},
        {"id": "track-3", "features": [0.2, 0.6]}
      ],
      "edges": [
        {"source": "track-1", "target": "track-2", "weight": 0.42,
         "co_occurrence_count": 3, "total_duration_seconds": 0.3,
         "avg_normalized_distance": 0.2, "algorithm_version": "cooccurrence-v1"}
      ],
      "pair_labels": [
        {"source": "track-1", "target": "track-2", "label": 1, "label_status": "labeled",
         "annotation_version": "v0.1", "review_status": "approved",
         "evidence": [{"start_seconds": 1.0, "end_seconds": 2.0, "description": "双方挥手回应；仅为结构示意"}]},
        {"source": "track-1", "target": "track-3", "label": null, "label_status": "insufficient_evidence"},
        {"source": "track-2", "target": "track-3", "label": null, "label_status": "unlabeled"}
      ]
    }
  ]
}
```

- 真实数据须自行完成授权、匿名化、证据复核和特征规范评审，再声明 `synthetic=false`；加载器验证结构，无法代替授权审核或判断人工标签是否正确。额外授权、标注及证据元数据可放在源 JSON 中，完整源内容参与数据 SHA-256 校验。
- 节点特征必须是固定维度的有限数值；不填标签、文件名中的类别或其他答案泄漏信息。训练与推理必须使用同一 `feature_spec` 的原始特征及提取方法。合成特征规范不能直接当真实特征使用。
- `edges` 是无向边列表，加载器按节点顺序构建对称共现矩阵；边权 `[0,1]`，无边填 0，对角线 0。重复边、自关系、不存在节点、非有限数值、重复窗口和不一致维度均拒绝。共现统计附加字段留作证据追溯，GCN 只消费 `weight`。
- 所有候选对来自 `pair_labels`，而不是非零边。`labeled` 必须配整数 0/1（不接受布尔值）；`insufficient_evidence`/`unlabeled` 必须配 `null`，从监督损失和指标中排除。重复无向候选、未知状态或其他标签值会报错。
- 至少三个独立 `group_id`，每个划分至少有一个已标注配对，训练集必须含正负两类。不满足条件直接报错；不会把未知记录补成负例，也不会反复尝试切分直到指标好看。
- 同一 `video_id` 必须属于同一组。同一人员、同源视频、同一次拍摄或连续视频切片必须由数据准备者合并到同一 `group_id`，避免泄漏；程序不能识别不同视频里是否出现同一真实人员。Track ID 仍仅在单视频内有效。

真实数据准备好后，在根目录执行：

```powershell
.\.venv\Scripts\python.exe -m ai_pipeline.train_gnn --input data/training --output-dir data/gnn-training/real-cpu-001 --epochs 100 --seed 42 --hidden-dim 16 --learning-rate 0.01
.\.venv\Scripts\python.exe -m ai_pipeline.evaluate_gnn --input data/training --checkpoint data/gnn-training/real-cpu-001/best.pt --output data/gnn-training/real-cpu-001/evaluation.json
```

也可将 `--input data/training` 替换为 `--input data/training/samples.json`。不指定 `--input` 时默认读 `data/training/`。

## 训练、切分与检查点

先对排序后的组 ID 按 `--seed` 确定性打乱，再将 `--val-fraction`（默认 0.2）及 `--test-fraction`（默认 0.2）分给验证和测试集，其余用于训练。比例针对**组数**，向下取整且验证、测试至少一组；不按标签或窗口数量分层，类别分布可能不均衡。每个视频的全部窗口始终位于同一集合。

只用训练组全部节点特征计算逐列均值和总体标准差；标准差小于 `1e-6` 的列用 1，随后在 `RelationGNN.forward` 中统一应用。训练、评测和 `predict_relations` 均传入**原始特征，不要手动重复标准化**。输入边权不做标准化。

CPU 单线程、固定随机种子；按窗口执行 Adam 和 `BCEWithLogitsLoss`，逐轮记录训练配对平均损失、验证配对平均损失及验证指标。仅验证损失严格下降时更新 `best.pt`，不以测试集选择轮次、阈值或超参数。训练脚本不运行测试集评测；评测命令单独读取保存的测试索引。

`best.pt` 与现有 `save_checkpoint`/`load_checkpoint` 兼容，附加 `training_metadata`：特征规范、标准化、数据版本和完整来源校验值、窗口键、切分索引和组、随机种子、训练配置、CPU 和依赖版本、最佳轮次及验证损失。旧检查点不含元数据时仍按原有不标准化的方式加载。`training-report.json` 保存完整损失和验证指标历史。当前是新训练入口，不含优化器状态恢复；中断后换新目录重新训练，失败目录不能当作完整成功产物。

评测要求输入数据与训练时的完整 SHA-256 一致（包括标签和证据），并使用保存的划分。文件路径可以变，但数据内容变更须建立新版本并重新训练；不会静默切换测试集。评测报告记录检查点 SHA-256，便于唯一定位权重。

现有 Mock 前端及无检查点 GNN 演示继续使用未训练模型；不会自动加载新训练权重。新权重可以通过既有 `gnn_run --checkpoint ...` 显式加载，但所提供的特征须与训练时的规范、维数和语义相同。

## 指标、基线与本机结果

评测对同一测试候选计算准确率、固定两类 `[0,1]` 的宏平均 F1、每类 F1、类别计数和混淆矩阵（行是真值、列是预测）。缺失类别 F1 的零分母按 0 计。GNN 概率阈值固定 0.5；非图基线为 `cooccurrence >= 0.5`，也包含无边候选，未使用测试标签调阈值。报告另附最多 20 条模型错误样本、过滤数、窗口数和 `probability_calibrated=false`。概率尚未校准，`trained=true` 仅说明权重经历训练。

2026-12-03 本机 CPU 实测：PyTorch `2.15.0+cpu`，15 个合成组，30 个窗口，训练/验证/测试 9/3/3 组；训练 60 轮，验证损失最优为第 34 轮。测试集 6 窗口、78 个有效配对（负例 66、正例 12），排除 12 个未知配对。

| 方法 | 合成测试准确率 | 合成测试宏平均 F1 | 混淆矩阵 `[[TN,FP],[FN,TP]]` |
| --- | --- | --- | --- |
| 加权 GCN | 0.8718 | 0.7824 | `[[59,7],[3,9]]` |
| 共现阈值基线 | 0.7821 | 0.7094 | `[[50,16],[1,11]]` |

这里类别不平衡，准确率会掩盖正例漏检；模型有 3 个漏检和 7 个误检，合成边权重叠及人工特征规律并不等价于真实动作证据。**这些数值不验证项目真实准确率 ≥ 0.80，不构成真实 GNN 优于非图模型的结论。** 换成授权真实数据后，需要保持固定划分、复核错误和标注，独立评测、校准并完成项目验收。

## 回归验证

```powershell
.\.venv\Scripts\python.exe -m pytest --cov=backend/app --cov=ai_pipeline --cov-report=term-missing --cov-fail-under=80 -q
```

测试覆盖标签过滤与错误数据、来源隔离、零边候选、手算指标、真实梯度更新、重复训练确定性、最佳轮次、标准化恢复、旧推理兼容、CLI 闭环及拒绝覆盖。`pytest.ini` 仅收集后端和算法测试目录，避免递归扫描本地训练数据或历史临时目录。
