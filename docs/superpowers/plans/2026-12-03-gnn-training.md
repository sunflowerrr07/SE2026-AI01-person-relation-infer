# GNN 训练与评测实施记录

**Goal:** 按用户 2026-12-03 提供的完整范围，实现 CPU 合成样本训练闭环及真实 JSON 数据替换入口。
**Architecture:** 独立数据模块、生成器、训练及评测命令；复用 RelationGNN 和既有检查点接口。训练集拟合标准化，验证集选择最佳损失；测试集独立报告，固定 0.5 分类阈值和共现基线阈值。
**Tech Stack:** Python、现有 PyTorch/PyG；不新增依赖。
**Spec:** 用户本轮三项需求及 docs/interaction-window-contract.md。

## 约束与决策
- 保持 Mock、默认未训练推理和旧检查点兼容；新检查点保存标准化及训练来源元数据。
- 数据集 envelope 含 dataset_version、feature_spec、synthetic、windows；每窗口含 group_id、video_id 及既有窗口字段。
- 对 group_id 确定性划分，同一 video_id 不允许归属多个 group；跨视频同人由标注方使用同一 group_id 隔离。
- synthetic=true 的样本与权重明确为流水线验证用途；不报告真实达标。
- 不写入用户已有未提交文件以外的无关内容，不提交数据与模型产物。

## Tasks
- [x] 1. 先测试生成复现、严格图/标签校验、未知标签过滤、来源隔离和空划分拒绝；实现 training_data.py 与 generate_training_data.py。
- [x] 2. 先测试指标手算、真实梯度更新、最佳检查点恢复和归一化推理一致性；实现 training.py、train_gnn.py、evaluate_gnn.py，扩展 gnn.py 可选元数据。
- [x] 3. 验证完整命令链、全部后端/算法测试与覆盖率；补充数据格式与运行文档，并记录实际合成结果。

## Review focus
重复无向标签/边、自关系与非有限输入必须拒绝；无边候选不能丢失；未知标签不成为负例；视频跨组必须拒绝；评测数据变更不得静默重新划分；归一化随权重恢复且不重复应用。

## 执行记录
用户已明确要求按此范围直接实现；当前工作区已有无关未提交文档与脚本，予以保留。训练输出均写 data/（已忽略），实现采用独立新模块。

数据模块首轮 12 项测试因模块尚不存在失败，随后实现通过；训练首轮 6 项测试因缺失训练模块和检查点元数据失败，随后实现通过。
本机实际生成 30 窗口并 CPU 训练 60 轮，最优 34 轮；独立测试 78 配对，GCN 准确率 0.8718、宏 F1 0.7824，阈值基线 0.7821/0.7094，全部仅合成流水线指标。
默认 pytest 首次扫描旧 data/pytest-vision-check-20261119 目录时遇到权限错误；将 testpaths 明确为现有 backend/tests 和 ai_pipeline/tests，不修改旧目录。后续全套检查正常执行。
独立审查仅发现旧窗口文档仍称无训练入口，已修正文档；未发现其他实质兼容或正确性问题。前端测试 5 项通过。
最终验证：`python -m pytest --cov=backend/app --cov=ai_pipeline --cov-report=term-missing --cov-fail-under=80 -q` 为 99 passed、1 skipped（真实 Neo4j 未配置），覆盖率 87.62%；两条现有依赖弃用警告。`git diff --check` 通过。
