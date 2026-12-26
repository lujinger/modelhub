# modelhub — AI 模型托管与推理网关

> 一个把训练好的模型（`.pth`）集中托管、对外提供统一 HTTP 推理入口的后端平台。  
> 重点在**后端工程能力**：模型是平台管理的资源，不是主角。

当前版本：**v0.5.0**（已发布）· 测试：**122 passed** · 迁移零漂移

## ✨ 核心能力

| 能力 | 说明 |
|---|---|
| 🔐 **认证安全** | JWT 无状态 access token + opaque 可吊销 refresh token（轮换 / 重放检测 / 乐观锁并发 / 单·全设备登出） |
| 📦 **模型注册表** | YAML 配置驱动，三层标识（部署实例名 / 算法架构 / 任务类型），激活态热切换 |
| 🧠 **推理网关** | 同步 + 异步推理；模型权重懒加载热切换；训练-推理预处理一致性；权重路径可移植 |
| ⚡ **异步任务** | 任务表持久化 + 状态机；抽象 `TaskBackend` 接口，进程内实现，预留 Celery 替换位 |
| 🛡️ **安全治理** | 限流多级降级（Redis→内存）、配额、IDOR 防护（越权返 404 防枚举）、结构化审计日志 |
| 📊 **可观测** | Prometheus 指标（HTTP + 推理）、`/metrics` 端点、运营统计聚合 API |
| 🐳 **一键部署** | Docker 多阶段构建 + compose（app + PostgreSQL + Redis），容器内真实推理 e2e 验证通过 |

## 🛠️ 技术栈

| 层 | 选型 |
|---|---|
| Web 框架 | FastAPI 0.168 + uvicorn |
| ORM / 迁移 | SQLAlchemy 2.0（异步）+ Alembic |
| 数据库 | PostgreSQL（生产）/ SQLite（本地，`DATABASE_URL` 切换） |
| 缓存 | Redis（限流计数器；v0.5.1 兼作 Celery broker） |
| 认证 | python-jose（JWT）+ bcrypt 5.1 |
| 推理 | PyTorch 2.7 + OpenCV（懒加载，缺失时降级 503） |
| 监控 | prometheus-client |
| 测试 | pytest 8 + httpx + pytest-asyncio |
| 部署 | Docker + docker-compose |

## 🚀 快速开始

### 本地开发

```bash
pip install -r requirements.txt
uvicorn main:app --reload
# 打开 http://localhost:8000/docs
```

### Docker 一键部署（app + PostgreSQL + Redis）

```bash
# 把 .env.example 复制为 .env，按需修改 MODEL_WEIGHTS_HOST_DIR（指向你本机权重目录）
docker compose up -d
# 健康检查：curl http://localhost:8000/api/health
# 指标端点：curl http://localhost:8000/metrics
```

> 权重文件（`.pth`）不入库，通过 `MODEL_WEIGHTS_DIR` 挂载；本地默认指向 `E:\retina_segmentation_app`，容器内为 `/models`。

## 📈 版本演进

| 版本 | 主题 | 关键交付 |
|---|---|---|
| v0.1.0 | 地基 | 配置 / 健康检查 / JWT 注册登录 / 防用户名枚举 |
| v0.2.0 | 模型注册表 | YAML 驱动只读清单 + 激活模型 + 参数量 FLOPs 实测回填 |
| v0.3.0 | 推理网关 | 同步推理 + base64 结果 + 模型懒加载热切换 + 训练推理一致性预处理 + vendored 模型 |
| v0.4.0 | 异步 + 安全治理 | 异步任务表 + TaskBackend 抽象 + IDOR + 限流多级降级 + 配额 + 审计 + 存储抽象 |
| v0.4.1 | 认证闭环 | refresh token（存哈希 + 轮换 + 重放检测 + 乐观锁并发 + 单/全设备登出） |
| v0.5.0 | 部署 + 可观测 | Docker 化 + Prometheus 指标 + 统计大盘 + 权重路径可移植 |
| v0.5.1 | 待做 | Celery 分布式任务（替换进程内实现，依赖 Linux） |

## 📁 项目结构
main.py                 # 入口：创建 app、注册路由、挂载中间件/异常处理器  
src/  
├── core/               # 配置(settings)、安全(jwt/密码/refresh)、限流、存储、指标、日志  
├── db/                 # 引擎、会话工厂、启动迁移  
├── models/             # SQLAlchemy ORM 模型 = 数据事实源（含 predictors/ vendored 模型类）  
├── schemas/            # pydantic 模型 = 输入输出契约（不含业务逻辑）  
├── routers/            # 薄控制器（参数校验 + 调用 service）  
└── services/           # 业务逻辑（auth / model_registry / model_service / task / audit / refresh / stats）  
tests/                  # 契约测试，按功能分文件  
migrations/             # Alembic 迁移（schema 唯一事实源）  
configs/                # models.yaml 模型资产配置  
docs/                   # 每版契约文档 + 架构决策  
deploy/                 # entrypoint / prometheus 配置  
Dockerfile · docker-compose.yml · .dockerignore  

**分层铁律**：业务逻辑不放 routers；跨域复用的动作进 services；routers 只做参数接收与 service 调用。

## 🔑 关键设计决策（精选）

完整 ADR 见 [`docs/01_项目总览与架构决策.md`](docs/01_项目总览与架构决策.md)，每版契约见 `docs/`。

- **D-002**：Alembic 是 schema 唯一机制，非生产启动自动 upgrade，旧库 stamp head，测试环境跳过——避免 `create_all` 与迁移双轨不一致。
- **D-005 / v0.4.1**：短期 access 用 JWT 无状态扛并发，长期 refresh 用 opaque 存哈希可吊销——「短期无状态 + 长期有状态」各取所长。
- **D-016**：异步任务抽象 `TaskBackend`，v0.4.0 进程内实现跑通闭环，v0.5.1 上 Linux 换 Celery，业务层零改动。
- **D-025**：refresh token 轮换 + 重放检测，用「条件 UPDATE + 检查 rowcount」的乐观锁处理并发刷新，跨 SQLite/PG 行为一致（不用 `FOR UPDATE`）。
- **D-030**：权重路径拆成「基目录 + 相对路径」，本地与容器一份配置通用，防路径穿越。

## 🧪 测试

```bash
pytest -q              # 全量（122 passed）
alembic check          # 模型与迁移零漂移门禁
```

测试矩阵按契约编号（T1–T71）覆盖：认证 / 注册表 / 推理 / 异步任务与 IDOR / 限流配额 / 审计 / refresh token / 统计 / 指标 / 权重路径。

## 📌 路线图

- [x] v0.5.0 部署与可观测
- [ ] v0.5.1 Celery 分布式任务（需 Linux / WSL2 环境）