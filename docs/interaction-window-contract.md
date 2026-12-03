# 单窗口互动二分类与图数据约定（草案 v0.1）

本约定用于单镜头、固定时间窗口内的可观察互动验证，不推断朋友、同事等社会关系。提交训练前由标注及测试角色评审；示例数值为字段形状示例，不是已评测模型或训练标签。

## 标注单位与标签

- 单位：同一视频、同一半开时间窗口 `[window_start, window_end)` 内的一对不同匿名轨迹；无向配对按 ID 排序，每窗口只标一条。Track ID 仅在单视频内有效，跨镜头身份尚未实现。
- `label: 1, label_status: "labeled"`：在窗口内能清晰观察到双方存在至少一次相互回应的互动，例如一人向另一人招手且对方回应，或双方面向彼此有可识别的轮流交谈动作。标注需提供可回看的帧号或时间片段及观察描述；仅靠接近、同行或共现不足以认定正例。
- `label: 0, label_status: "labeled"`：双方在同一窗口足够清晰且同时可观察，标注员检查完整可用片段后，明确可见双方各自独立活动，未出现上述相互回应。遮挡、离画或画面质量不足以排除互动时不能标 0；“没有共现记录”本身不是负例。
- `label: null, label_status: "insufficient_evidence"`：时间不足、遮挡、身份切换、画质不足或难以判断是否回应；`label: null, label_status: "unlabeled"`：尚未完成标注。两类都不参与监督损失，也不作为负例。
- 双人复核争议样本并记录标注规则版本、标注人匿名 ID、复核结果、数据授权及版本。不得使用验证/测试标签派生训练特征或划分。

## 一个窗口的建议 JSON 结构

```json
{
  "schema_version": "interaction-window-v0.1",
  "video_id": "video-anon-01",
  "window_start": 0.0,
  "window_end": 10.0,
  "nodes": [
    {"id": "track-1", "features": [0.6, 0.9]},
    {"id": "track-2", "features": [0.7, 0.8]}
  ],
  "edges": [{"source": "track-1", "target": "track-2", "weight": 0.42,
             "co_occurrence_count": 3, "total_duration_seconds": 0.3,
             "avg_normalized_distance": 0.2, "algorithm_version": "cooccurrence-v1"}],
  "pair_labels": [{"source": "track-1", "target": "track-2", "label": 1,
                   "label_status": "labeled", "evidence": [{"start_seconds": 1.0, "end_seconds": 2.0, "description": "双方挥手回应"}],
                   "annotation_version": "v0.1", "review_status": "pending"}]
}
```

- 节点 `features` 是固定维度、有限的数值向量；示例中的两维仅展示格式，实际语义、归一化、缺失值处理须训练前冻结，不得把标签写进特征。`nodes` 顺序需与矩阵行列一致。
- 由 `edges.weight` 构造对称 `N×N` 共现矩阵，对角线为 0，未观测边填 0；现有 `gnn.py` 只消费单个 `[0,1]` 标量边权，其余证据留作追溯。0 表示未观察到非零输入边，并不代表标签 0。
- 训练候选对来自 `pair_labels` 中 `label_status=labeled` 且 `label` 为 0/1 的记录，映射为 `K×2` 节点索引和 `K` 标签；证据不足/未标注单独保存并排除监督损失。注意现有默认推理只选非零边；无边候选须显式传 `pairs`。
- 2026-12-03 新增 `training_data.py`、`train_gnn.py` 和 `evaluate_gnn.py`：将上述窗口加入带 `dataset_version`、`feature_spec`、`synthetic` 的 `windows` 外层，并为每窗口提供 `group_id`，即可使用训练加载器；完整格式和命令见 [训练操作说明](gnn-training.md)。`gnn_run.py` 仍读取 M2 报告及独立 ID→特征映射，保留原有演示入口。
- 划分先于归一化与采样，按身份或视频源隔离，避免相邻帧和同一实体跨集合泄漏；单独记录数据版本、切分、随机种子、模型及特征规范。
