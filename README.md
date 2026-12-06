# 航策 Flightwise

面向团队差旅的航班比较与共享预算决策平台。通过外部航班 API 查询或本地 CSV/Excel 导入，为不同目的地、出行时间和同行人数生成可比较的方案，并导出业务报告。

项目网站：[sunyinluo.asia/flightwise](https://sunyinluo.asia/flightwise/)。网站运行状态和供应商服务取决于实际部署环境。

## 功能

- **两种数据入口**：在线航班查询、报价文件上传；另保留历史航班数据分析。
- **团队出行约束**：共享总预算、出发和到达时间、1–9 人小组、同班或分开乘坐、共享库存检查。
- **三种报价方案目标**：优先节省费用、缩短出行时间、控制个人额外耗时以改善公平性。
- **结果呈现**：候选航班、方案比较、出行时间轴、预算分配和 HTML 报告导出。
- **账号隔离**：不同账号的文件、分析结果和报告分别管理。

方案计算使用混合整数线性规划。历史数据中的表列准点指标与实时报价的费用、时长属于不同分析流程；历史指标不代表未来准点概率。方案只用于比较，不执行订票或锁定座位。

## 技术与目录

| 目录 | 内容 |
|---|---|
| `frontend/` | React、TypeScript、Vite、ECharts 前端 |
| `services/profile/` | FastAPI 账号与身份服务 |
| `services/dataset/` | 文件导入、数据质量处理、外部报价和库存字段归一化 |
| `services/analytics/` | SciPy 优化求解、分析与报告生成 |
| `platform_core/` | 配置、认证、数据库及共享出行规则 |
| `deploy/` | MySQL 初始化、Dockerfile、Kubernetes Helm Chart |
| `samples/` | 历史节选及明确标为 SYNTHETIC 的人工约束样例 |
| `tests/` | 后端接口、数据处理、优化和报告测试 |
| `docs/` | 数据说明、部署说明与源码来源 |

本地开发默认使用 SQLite；Docker Compose 使用 MySQL，并为三个业务服务建立独立逻辑数据库。

## Docker Compose 启动

需要 Python 3.12 和已启动的 Docker Engine / Docker Desktop（Linux containers、Compose v2）。从项目根目录执行：

```bash
python scripts/configure_local.py
docker compose up -d --build
docker compose ps
```

打开 [http://127.0.0.1:8080/](http://127.0.0.1:8080/)，注册自己的测试账号。配置脚本会生成随机 `.env`，不会覆盖已有文件。`.env.example` 仅用于查看字段。

结束本地演示：`docker compose down`；默认保留数据库和上传文件的数据卷。

## 本地开发

需要 Python 3.12、Node.js 22.12 或以上，以及 `frontend/package.json` 指定的 pnpm。以下命令在项目根目录执行。

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
cd frontend
corepack pnpm install --frozen-lockfile
cd ..
.\.venv\Scripts\python.exe scripts/dev.py
```

macOS / Linux：

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
cd frontend
corepack pnpm install --frozen-lockfile
cd ..
.venv/bin/python scripts/dev.py
```

打开 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。三个 API 的文档端口分别为 `8011/docs`、`8012/docs`、`8013/docs`。在启动终端按 Ctrl+C 停止服务。

文件模式不需要供应商密钥。在线查询需要自行配置获授权的供应商凭据，例如运行 `python scripts/configure_serpapi.py` 写入自己的 SerpApi Key；查询可能消耗供应商额度。

## 样例和验证

- `samples/flights_2022-01-01.csv`：945 行原始历史节选，通过历史数据入口导入。
- `samples/*-SYNTHETIC.csv`：人工报价文件，通过报价文件入口导入，用于检查预算、人数和库存约束。
- 数据口径与样例设置见 [数据说明](docs/DATA.md)。

在安装依赖的 Python 环境中运行后端检查：

```bash
python -m pytest -q
```

前端检查：

```bash
cd frontend
node tests/data.cjs
corepack pnpm build
```

Kubernetes 部署见 [部署说明](docs/DEPLOYMENT.md)。源码来源及本次整理范围见 [源码说明](docs/SOURCE.md)。

本仓库不包含生产账号、真实密钥、用户数据库、原始百万行工作簿、学校报告、录屏或绑定原服务器身份的运维记录。
