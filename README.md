# 数据库实例管理系统

Django + DRF + Celery 实现的数据库实例管理系统

## 文档导航

- [USAGE.md](USAGE.md) —— 使用流程，按考点逐条验证的操作路径
- [VERIFICATION.md](VERIFICATION.md) —— 功能验证报告，含实际运行输出

## 功能清单

| 考点 | 实现 |
| --- | --- |
| 多表模型 + 外键 | `Department` → `Cluster` → `DBInstance` 三级关联，加 `DailyInstanceStat` 统计表 |
| CRUD 接口 | 三套 ModelViewSet + 统计只读接口，支持筛选/搜索/排序/分页 |
| 主动探测 API | `POST /api/instances/{id}/probe/`，TCP 端口连通性探测，同步返回耗时与失败原因 |
| 12h 密码轮换 + 加密 | Celery Beat 每 12 小时触发，密码 Fernet 对称加密落库 |
| 每日统计入库 | 每天 00:00 按部门 × 集群统计实例数量，`update_or_create` 幂等写入 |
| 周期端口巡检 | 每 30 分钟并发探测全部启用实例，结果回写状态（附加能力） |
| 请求耗时中间件 | `RequestTimingMiddleware`，写日志 + 响应头 `X-Request-Duration-Ms` |

## 快速开始

```bash
# 1. 创建虚拟环境并安装依赖（用 uv 更快，也可用 python -m venv + pip）
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 生成新的加密密钥并填入 .env 的 FIELD_ENCRYPTION_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 3. 初始化数据库
.venv/Scripts/python.exe manage.py migrate

# 4. 生成演示数据（3 部门 / 6 集群 / 20 实例）
.venv/Scripts/python.exe manage.py seed_demo

# 5. 启动 Web
.venv/Scripts/python.exe manage.py runserver
```

打开 http://127.0.0.1:8000/api/ 可浏览所有接口（DRF 可视化页面）。

### 启动 Celery（需要 Redis）

```bash
# 启动 Redis
docker run -d --name dim-redis -p 6379:6379 redis:7-alpine

# worker（处理任务）
.venv/Scripts/celery.exe -A config worker -l info -P solo

# beat（周期调度，另开终端）
.venv/Scripts/celery.exe -A config beat -l info
```

> Windows 上 worker 必须加 `-P solo`，默认的 prefork 池不支持。

### 不启 Redis 也能验证

```bash
# 手动触发轮换（默认只处理 12 小时未轮换的实例）
.venv/Scripts/python.exe manage.py rotate_credentials --dry-run   # 先看命中多少
.venv/Scripts/python.exe manage.py rotate_credentials
.venv/Scripts/python.exe manage.py rotate_credentials --instance-id 1

# 手动生成统计（默认昨天）
.venv/Scripts/python.exe manage.py build_daily_stats --date 2026-12-15
.venv/Scripts/python.exe manage.py build_daily_stats --start 2026-12-01 --end 2026-12-07
```

## 接口清单

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET/POST | `/api/departments/` | 部门列表 / 创建 |
| GET/PUT/PATCH/DELETE | `/api/departments/{id}/` | 部门详情 / 更新 / 删除（有集群时返回 409） |
| GET/POST | `/api/clusters/` | 集群列表 / 创建，支持 `?department=&engine=` |
| GET/PUT/PATCH/DELETE | `/api/clusters/{id}/` | 集群详情 |
| GET/POST | `/api/instances/` | 实例列表 / 创建，支持 `?department_code=&status=&probe_ok=` |
| GET/PUT/PATCH/DELETE | `/api/instances/{id}/` | 实例详情 |
| POST | `/api/instances/{id}/probe/` | **主动探测** TCP 端口可达性 |
| POST | `/api/instances/probe-batch/` | 按集群批量探测（附加能力） |
| POST | `/api/instances/{id}/rotate-credential/` | 手动轮换密码，返回脱敏值 |
| POST | `/api/instances/{id}/reveal-credential/` | 查看明文凭证（应加二次鉴权） |
| GET | `/api/stats/` | 每日统计列表，支持 `?stat_date=&department=` |
| POST | `/api/stats/rebuild/` | 手动重建某日统计（幂等） |

### 示例

```bash
# 探测实例
curl -X POST http://127.0.0.1:8000/api/instances/1/probe/
# {"reachable": true, "host": "127.0.0.1", "port": 3306, "latency_ms": 1.23,
#  "error_code": null, "error_message": null, "checked_at": "..."}

# 验证耗时中间件（看响应头）
curl -i http://127.0.0.1:8000/api/instances/ | grep -i x-request-duration

# 重建统计
curl -X POST http://127.0.0.1:8000/api/stats/rebuild/ \
  -H "Content-Type: application/json" -d '{"stat_date":"2026-12-15"}'
```

## 目录结构

```
db-instance-manager/
├── config/                    # 项目配置，不含业务逻辑
│   ├── celery.py              # Celery 应用 + beat_schedule（12h 轮换 / 每日统计 / 30m 巡检）
│   ├── settings/
│   │   ├── base.py            # 公共配置
│   │   ├── dev.py             # 开发：SQLite + DEBUG
│   │   └── prod.py            # 生产：PostgreSQL + 强制环境变量 + 安全头
│   └── urls.py
├── apps/
│   ├── common/                # 基础设施，无业务语义
│   │   ├── crypto.py          # Fernet 加解密 + 脱敏
│   │   ├── middleware.py      # 请求耗时统计
│   │   ├── pagination.py      # 统一分页
│   │   └── exceptions.py      # 统一错误响应
│   └── instances/             # 核心业务
│       ├── models.py          # 4 张表 + 约束 + 索引
│       ├── api/               # 接入层：只做 HTTP 语义转换
│       ├── services/          # 应用层：被 views 和 tasks 共用
│       │   ├── probe.py       # TCP 探测
│       │   ├── credential.py  # 密码生成/加密/轮换
│       │   └── statistics.py  # 分组聚合统计
│       ├── tasks.py           # Celery 任务（薄封装）
│       ├── management/commands/  # 手动触发命令
│       └── tests/             # 82 个测试
└── scripts/
```

## 关键设计说明

### 为什么密码用对称加密而不是哈希

实例密码必须能被还原出来用于真实连接数据库，哈希不可逆。选用 `cryptography`
的 Fernet（AES-128-CBC + HMAC-SHA256），自带完整性校验，密文被篡改会在解密时抛错。
密钥从环境变量读取，`.env` 已在 `.gitignore` 中排除。

### 为什么探测是同步接口而不是 Celery 任务

题目语义是「探测某个实例是否可达」，属于即时查询。异步化会逼调用方轮询，反而复杂。
代价是请求会被 socket 超时阻塞，因此强制超时（默认 2.5s，可配置）且设上限 10s。
若未来实例规模变大，可改为「提交任务 + 查询结果」两段式，`ProbeService` 无需改动。

### 为什么业务逻辑放在 services 而不是 views 或 tasks

三个业务能力各有 2 个调用方（HTTP 接口 + Celery 任务）。放进 services 层，
两个调用方共用同一份逻辑；同时 service 函数接受纯参数（如 `probe(host, port)`）
而非 request 对象，天然可单测、可 mock。

### 为什么统计用 update_or_create

任务重跑（手动补数据、Beat 抖动、部署重试）必须幂等。依赖
`uniq_daily_stat_date_dept_cluster` 唯一约束兜底，即使并发执行也不会产生重复行。

### 为什么统计默认统计「昨天」

任务在 00:00 触发，此时「今天」刚开始，统计今天等于统计一个空壳；统计昨天才是完整的一天。

### 为什么 Beat 调度硬编码在 celery.py

笔试题要求可复现，硬编码 `beat_schedule` 少一个依赖、少一次迁移。
生产环境如需动态调整，可换用 `django-celery-beat`。

## 测试

```bash
.venv/Scripts/python.exe manage.py test          # 82 个测试
.venv/Scripts/python.exe manage.py test apps.instances.tests.test_probe -v 2
```

覆盖：加解密往返与篡改检测、探测的 4 种失败分支、轮换的增量筛选与幂等、
统计的聚合正确性与重跑、API 的密码不外露、中间件的异常路径耗时、任务签名一致性。

## 已知限制与生产化建议

1. **认证**：当前 `AllowAny` 便于演示，生产应改为 `IsAuthenticated` 并接入 JWT/OAuth。
2. **凭证查看**：`reveal-credential` 应加二次认证（OTP）与审批流，当前仅记录日志。
3. **密钥轮换**：`FIELD_ENCRYPTION_KEY` 更换后旧数据无法解密，需用 `MultiFernet` 做平滑轮换。
4. **探测并发**：`probe-batch` 串行执行，实例多时应改为 Celery 并发或 asyncio。
5. **密钥存储**：生产建议用 Vault / KMS 替代环境变量。
6. **静态文件**：生产需 `collectstatic` 并交由 Nginx 托管。
