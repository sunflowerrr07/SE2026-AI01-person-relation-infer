# SE2026-AI01-person-relation-infer
基于图像数据的人员关系推断与判别系统，使用YOLOv8、ByteTrack、PyTorch Geometric、Neo4j、FastAPI、Vue3实现。

项目规范见 [AGENTS.md](AGENTS.md)，分阶段计划见 [开发计划](docs/superpowers/plans/2026-11-12-development-plan.md)。

人员互动 GNN 已提供独立 CPU 训练与评测入口，含可复现合成样本、来源隔离划分和非图基线，见 [训练操作说明](docs/gnn-training.md)。合成指标仅用于验证流程，不作为真实场景验收依据；现有 Mock 演示仍使用原入口。

## 已归档成果

2026-12-14 将本地已完成的代码、设计文档、计划书 PDF/页面预览和合成实验产物一并归档。文档位于根目录及 `docs/`，计划书的两轮渲染位于 `plan_render_v11/` 和 `plan_render_v11_iter2/`。

- `data/interaction-demo-001/`：明确标识的合成动画、画面预览、对应特征和脚本标签。
- `data/training-synthetic/samples.json`：可复现的合成带标签图数据。
- `data/gnn-training/synthetic-cpu-001/`：合成数据训练的最佳检查点、训练历史和独立测试报告；不证明真实场景准确率。
- `data/m2-mock-demo.json`、`data/m3-gnn-demo.json`：Mock/未训练 GNN 演示结果；`data/m3-query-benchmark.json` 仅是内存仓储本地计时，不代表真实 Neo4j 性能。
- `start-dev.ps1`：本地演示启动脚本；未配置 `API_TOKEN` 时为当前会话随机生成令牌，前后端使用同一令牌。
- `ai_pipeline/verify_video.py`：本地 YOLOv8/ByteTrack 观测导出入口，需另备授权视频和本地权重，不生成互动真值标签。

以上 `data/` 文件是逐项选入的合成实验归档；其他 `data/` 内容继续被忽略。环境依赖、测试临时文件、运行数据库、审计记录、用户上传媒体和原始视频均不归档到 GitHub。

M1 核心后端已按用户缩定范围封存，见 [验收记录](docs/m1-acceptance.md)。M2 的 Mock 和本地媒体运行方式见 [视觉流水线说明](ai_pipeline/README.md)。

M2 本地实验范围已验收。M3 的 PyG 推理、M2 数据衔接和多跳查询使用方式见 [M3 实现说明](docs/m3-implementation.md)。当前测试环境安装 CPU 版 PyTorch；后续启用 GPU 时须切换到与 torchvision 一致的 CUDA wheel。

M4 前端与本地演示链路已接通，验证范围和剩余事项见 [项目验收记录](docs/final-acceptance.md)。

## 本地 Python 环境

项目使用 Python 3.12。Windows PowerShell 中：

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest
```

`.venv` 不提交仓库；重建时用可用 Python 3.12 执行 `python -m venv .venv`。虚拟环境依赖创建它的 Python，本机使用 Codex 自带运行时，升级或移动后须重建。

当前后端为开发中版本，可通过环境变量配置单个开发用户并启动：

```powershell
$env:API_USER = 'developer'
$env:API_TOKEN = '<自行生成的强随机令牌>'
$env:GRAPH_REPOSITORY = 'memory'
python -m uvicorn backend.app.config:create_from_environment --factory
```

SQLite 任务和审计记录默认位于 `data/`，可用 `APP_DATA_DIR` 调整。此开发配置尚不具备完整用户管理、媒体授权和生产安全控制，不可用于真实敏感数据。内存图谱在进程重启后丢失。

## 前端与演示

先按上面的方式启动后端，并安装 `requirements.txt`、`ai_pipeline/requirements.txt` 和 `ai_pipeline/requirements-gnn.txt`；CPU 版 PyTorch 的安装顺序见 M3 说明。要在同一个开发令牌下浏览审计，可设置 `API_ROLE=admin`（仅用于本地演示）。另开 PowerShell：

```powershell
cd frontend
npm ci
npm run dev
```

访问终端打印的 `http://127.0.0.1:5173/`，输入后端的令牌。选择授权的 PNG/JPG 或 MP4/AVI/MOV（最多 16 MB），勾选授权声明后运行演示。Vite 将 `/api` 代理到 `127.0.0.1:8000`；FastAPI 也允许本地 5173 跨域。令牌仅保存在当前页面内存，刷新后需重新输入。

任务页面显示进度，图谱页可点击节点查询 1–4 跳关联，隐私页由管理员或审计令牌查看访问记录。上传文件保存在 `APP_DATA_DIR/media/`，当前不提供自动清理或生产级授权证明管理；演示结束后应按数据管理要求处理。任务和审计存 SQLite，默认内存图谱重启即清空。

联调验证：启动两个服务后，在项目根目录设置 `SMOKE_API_TOKEN` 为有管理员权限的本地令牌，执行 `.\.venv\Scripts\python.exe frontend/scripts/smoke.py`。前端测试与构建：`cd frontend; npm test; npm run build`。

## Neo4j 配置

M1 已提供内存仓储和真实 Neo4j 仓储适配器。内存模式仅供本地开发和单元测试，图数据不持久化，也不验证 Neo4j 的 Cypher、约束或连接行为；上线或集成验证必须使用真实数据库，禁止故障时静默回退。

1. 本地：安装 [Neo4j Desktop](https://neo4j.com/download/)，创建并启动数据库，设置凭据。使用 `bolt://localhost:7687`，确认 Bolt 端口可达。
2. 云端：在 [Neo4j Aura](https://neo4j.com/cloud/aura/) 创建可用免费实例，保存控制台提供的连接 URI、用户名和密码；使用加密 `neo4j+s://` URI。
3. 通过环境变量 `GRAPH_REPOSITORY=neo4j`、`NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD`、`NEO4J_DATABASE` 注入配置；内存模式显式设置 `GRAPH_REPOSITORY=memory`。不要提交凭据。配置入口在 Neo4j 模式启动时验证连接。真实数据库测试另用 `TEST_NEO4J_URI`、`TEST_NEO4J_USER`、`TEST_NEO4J_PASSWORD`、可选 `TEST_NEO4J_DATABASE` 配置，运行 `python -m pytest -m integration`。

## M2 时安装 AI 依赖

当前不安装大型 AI 依赖。以下为 Windows、Python 3.12、CUDA 12.6 候选命令；安装前在 [PyTorch](https://pytorch.org/get-started/previous-versions/) 和 [PyG](https://pytorch-geometric.readthedocs.io/en/latest/install/installation.html) 核对版本与 wheel 兼容性。驱动支持 CUDA 12.6 不代表已安装 CUDA Toolkit，实际可用性以 PyTorch 检查为准。

```powershell
python -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu126
python -m pip install torch-geometric ultralytics
python -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())"
```

PyG 可选原生扩展应根据最终 PyTorch/CUDA 组合从对应 wheel 页面单独安装，不要混用版本。GPU 不可用时先检查驱动和 wheel。
