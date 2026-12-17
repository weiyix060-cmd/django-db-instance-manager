# 功能验证报告

对笔试题方案 A 的 5 个考点逐条实测的记录。所有输出均为真实运行结果，非推测。

**验证时间**：2026-12-17
**验证环境**：Windows 11 / Python 3.13.14 / Django 5.2.20 / DRF 3.18.3 / Celery 5.7.0
**数据库**：SQLite（`db.sqlite3`）
**Celery broker**：Redis 7-alpine（Docker）

## 总览

| 考点 | 结论 | 关键证据 |
| --- | --- | --- |
| 1. 多表模型 + 外键 | 通过 | 3 部门 / 6 集群 / 20 实例，跨两级外键查询正常 |
| 2. CRUD + TCP 探测 | 通过 | 三套 CRUD 全状态码符合预期；探测覆盖可达/拒绝/超时三分支 |
| 3. 12h 密码轮换 + 加密 | 通过 | 库中存 120 字符 Fernet 密文；真实 Celery 任务轮换 20 条 |
| 4. 每日统计入库 | 通过 | 6 组「部门 × 集群」入库，重跑幂等 |
| 5. 请求耗时中间件 | 通过 | 正常与 404 响应均带 `X-Request-Duration-Ms` |

自动化测试：**82 个全部通过**（`Ran 82 tests in 2.012s / OK`）。

---

## 考点 1：多表模型设计

### 模型与外键关系

```
Department          字段 6 个   外键: 无
Cluster             字段 8 个   外键: department → Department
DBInstance          字段 16 个  外键: cluster → Cluster
DailyInstanceStat   字段 8 个   外键: department + cluster
```

### 实际数据

```
部门 3 | 集群 6 | 实例 20
```

### 跨两级关联查询

```
实例 trade-master-01 → 集群 核心交易库 → 部门 基础架构部
```

接口返回中同时包含 `cluster_name` 与 `department_name`，证明两级外键都可用：

```json
{
  "id": 23, "name": "trade-master-01", "host": "10.10.1.11", "port": 3306,
  "cluster_name": "核心交易库", "department_name": "基础架构部"
}
```

### 约束与索引

| 约束名 | 作用 |
| --- | --- |
| `uniq_cluster_dept_code` | 同部门下集群编码唯一（不同部门可重名） |
| `uniq_instance_cluster_name` | 同集群下实例名唯一 |
| `uniq_instance_host_port` | `host:port` 全局唯一 |
| `uniq_daily_stat_date_dept_cluster` | 统计表幂等键 |

索引：`idx_instance_rotated_at`（支撑轮换任务增量筛选）、`idx_stat_date_dept`（统计按日期查询）、`idx_instance_active` 等，共 6 个显式索引（另有 `created_at` 的 `db_index=True`）。

---

## 考点 2：CRUD 接口与 TCP 探测

### 三套 CRUD

```
部门 增201 改200 查200 删204
集群 增201 改200 查200 删204
实例 增201 改200 查200 删204
```

实例创建响应**不含 password 字段**（实测 `含password=False`），这是刻意设计：写序列化器 `password` 设为 `write_only`，读序列化器完全不含该字段。

### TCP 探测三种分支

| 场景 | 返回 | 说明 |
| --- | --- | --- |
| 本地开放端口 | `200 reachable=True latency=0.74ms` | 成功建连 |
| 本地关闭端口 | `200 reachable=False error=connection_refused` | errno 映射为稳定错误码 |
| 内网不可达地址 | `200 reachable=False error=timeout` | 超时 2.5s 后返回 |

探测结果会回写到实例，实测状态自动变更：

```
探测前: status=unknown, last_probe_ok=null
探测后: status=online,  last_probe_ok=true
```

返回结构化结果而非布尔值，是为了区分「连接被拒绝」与「超时」——两者排障方向完全不同。

---

## 考点 3：密码加密与 12 小时轮换

### 加密存储实证

```
数据库字段值前 40 字符: gAAAAABrI4OWPUuLQGSKe_ua_0dkM9LH3IjdXgfm...
字段总长度:  120 字符
明文长度:     24 字符
是否等于明文: False
Fernet 格式:  True (gAAAAA 开头)
可正确解密:   True
```

密钥来自 `.env` 的 `FIELD_ENCRYPTION_KEY`，该文件已被 `.gitignore` 排除（`git ls-files` 中不存在）。

### 调度配置

```
rotate-instance-credentials-every-12h
  task:     apps.instances.tasks.rotate_instance_credentials
  crontab:  0 0,12 * * *        (每天 00:00 与 12:00)
  minute=0, hour='0,12'

build-daily-instance-stats
  task:     apps.instances.tasks.build_daily_instance_stats
  crontab:  0 0 * * *           (每天 00:00)
  minute=0, hour=0
```

时区：`Asia/Shanghai`，与 Django `TIME_ZONE` 一致。

### Celery 真实运行验证

启动 Redis 容器 + worker + beat 后，通过真实 broker 发送任务：

```
已将 20 个实例设为到期
轮换任务已入队  task_id=2405b7a2-e698-4e91-bcb9-d91a1e08828e
统计任务已入队  task_id=1ed9c1d5-1f56-4e33-9246-aeef84be1450

轮换结果: {'scanned': 20, 'rotated': 20, 'skipped': 0, 'failed': 0}
统计结果: {'stat_date': '2026-12-16', 'groups': 6, 'written': 6}
```

worker 侧日志确认任务被真实消费执行：

```
[14:39:18] Task rotate_instance_credentials[2405b7a2...] received
[14:39:18] 开始密码轮换任务 batch_size=100 dry_run=False instance_id=None
[14:39:18] 密码轮换完成：{'scanned': 20, 'rotated': 20, 'skipped': 0, 'failed': 0}
[14:39:18] Task rotate_instance_credentials[2405b7a2...] succeeded in 0.056s
```

### beat 触发机制验证

`crontab(0, "0,12")` 要等到 00:00 才触发，无法实时等待。因此用一个 10 秒间隔的临时调度脚本验证调度器本身：

```
[14:40:46] beat: Starting...
[14:40:56] Scheduler: Sending due task verify-beat-trigger
[14:41:06] Scheduler: Sending due task verify-beat-trigger
```

间隔精确 10 秒，worker 同步收到两次任务。**这证明调度机制正常工作**，配置为 `0 0,12` 时即在 00:00 与 12:00 触发。验证脚本用后已删除，未留在仓库。

### 增量筛选与幂等

```
第一次执行: scanned=1, rotated=1, skipped=19
立即再执行: scanned=0, rotated=0, skipped=20
其他实例密文变化数: 0
```

刚轮换过的实例被正确跳过，不会重复轮换。

### 周期巡检任务（probe_all_instances）

第三个周期任务，每 30 分钟并发探测全部启用实例：

```
probe-all-instances-every-30m
  task:     apps.instances.tasks.probe_all_instances
  crontab:  */30 * * * *        (每 30 分钟)
  kwargs:   {'limit': 200}
  expires:  1500s               (25 分钟，避免堆积过期任务)
```

真实 broker 执行结果：

```
待探测: 20 个
入队 task_id=2c309734-59d6-4d6c-8b50-959baa8f12d9
结果: {'total': 20, 'reachable': 0, 'failed': 20, 'errors': 0, 'max_workers': 16}
总耗时: 5.9s
```

状态回写验证：

```
已探测: 20 / 21
  offline: 20  unknown: 1
  样本 order-master-01: status=offline ok=False latency=2502ms
```

`failed=20` 是预期结果——演示数据是 `10.10.1.11` 这类内网地址，本机不可达，全部等满 2.5 秒超时。

**耗时对比**：同一批 20 个实例，串行实现实测 **50.7 秒**，并发后 **5.9 秒**，快 8.6 倍。

---

## 考点 4：每日统计入库

### 聚合结果

```
2026-12-17  BIZ    × order        total=4  active=4
2026-12-17  BIZ    × user         total=3  active=3
2026-12-17  DATA   × dw           total=4  active=4
2026-12-17  DATA   × olap         total=3  active=3
2026-12-17  INFRA  × core-trade   total=4  active=4
2026-12-17  INFRA  × gateway      total=2  active=2
```

合计 20 条实例，与实例表总数一致。

### 幂等性

```
首次生成:   {'groups': 6, 'created': 6, 'updated': 0}
重复执行:   {'groups': 6, 'created': 0, 'updated': 6}
该日期记录数: 6  (未增加)
```

依赖 `update_or_create` + `uniq_daily_stat_date_dept_cluster` 唯一约束，任务重跑与并发执行都不会产生重复行。

### 空集群补零

统计以 `Cluster` 为主表左连接，没有任何实例的集群也会产出 `total=0` 的记录，避免报表缺行被误认为数据丢失。

---

## 考点 5：请求耗时中间件

### 响应头实测

| 请求 | 状态 | `X-Request-Duration-Ms` |
| --- | --- | --- |
| `GET /api/` | 200 | 5.16 |
| `GET /api/instances/` | 200 | 7.06 |
| `GET /api/instances/999999/` | 404 | 4.17 |

**最后一行是关键**：404 响应同样带耗时头，说明中间件用 `try/finally` 覆盖了异常路径。常见实现只包正常路径，导致最需要关注的错误请求反而没有耗时数据。

### 实现要点

- 注册在 `MIDDLEWARE` 最外层，覆盖后续所有中间件与视图的耗时
- 用 `time.perf_counter()` 而非 `time.time()`：单调时钟，不受 NTP 校准影响
- 耗时同时写入日志与响应头，`curl -i` 即可验证
- 超过 1s 的请求降级为 WARNING 级别，便于发现慢接口

---

## 自动化测试

```
$ python manage.py test
Ran 82 tests in 2.012s
OK

$ python manage.py check
System check identified no issues (0 silenced).
```

### 按考点分布

| 考点 | 测试文件 | 数量 |
| --- | --- | --- |
| 加解密 | `test_crypto.py` | 6 |
| TCP 探测 | `test_probe.py` | 8 |
| 凭证轮换 | `test_credential.py` | 13 |
| 每日统计 | `test_statistics.py` | 9 |
| CRUD / 探测 / 统计接口 | `test_api.py` | 23 |
| 耗时中间件 | `test_middleware.py` | 4 |
| Celery 任务 | `test_tasks.py` | 19 |
| **合计** | | **82** |

### 几个值得说明的测试

- `test_password_encrypted_at_rest` —— 断言库中存的值不等于明文，且能正确解密
- `test_same_plaintext_produces_different_ciphertext` —— 同一明文两次加密结果不同（Fernet 带随机 IV）
- `test_tampered_ciphertext_raises` —— 篡改密文后解密抛 `DecryptionError`
- `test_rotate_only_due_instances` —— 刚轮换过的实例不被重复轮换
- `test_empty_cluster_is_zero_not_missing` —— 空集群补零而非缺行
- `test_header_on_4xx` —— 异常响应也带耗时头
- `test_bound_tasks_have_self_parameter` —— 用源码 AST 校验 `bind=True` 的任务首参数必须是 `self`

---

## 验证过程中发现并修复的缺陷

### 1. Celery 任务签名错位

`build_daily_instance_stats` 装饰器写了 `bind=True`，但函数签名漏了 `self` 参数。Celery 会把 Task 对象当作第一个位置参数（即 `stat_date`）传入，导致 `date.fromisoformat` 收到非字符串而抛 `TypeError`。

```
TypeError: fromisoformat: argument must be str
```

这类错误在真实 worker 中只表现为任务失败，日志里看不到根因。是在 eager 模式（`.apply()`）下执行才立刻暴露的。

修复后补了回归测试 `test_bound_tasks_have_self_parameter`，用 AST 读源码校验首参数——因为 Celery 构建 `task.run` 时已剥离 `self`，读签名无效。

### 2. 创建接口不返回主键

`get_serializer_class` 在 create 时返回写序列化器，而写序列化器不含 `id`，客户端拿到 `201` 后无法得知新资源主键，还得再查一次列表。

修复：create / update 后统一用读序列化器返回。

### 3. DRF 自动唯一校验抢先执行

`UniqueTogetherValidator` 先于自定义 `validate()` 执行，错误落在 `non_field_errors`：

```json
{"non_field_errors": ["字段 department, code 必须能构成唯一集合。"]}
```

前端无法定位到具体字段。修复：Meta 中设 `validators = []`，交由自定义 `validate()` 给出字段级错误：

```json
{"code": ["部门 INFRA 下已存在编码为 core-trade 的集群"]}
```

### 4. `.gitignore` 漏了 celerybeat 的 WAL 文件

原规则 `celerybeat-schedule.*` 只匹配带点号的后缀，而 SQLite WAL 模式产生的是 `celerybeat-schedule-shm` 和 `celerybeat-schedule-wal`（无点号），跑完 beat 后会出现在 `git status` 里。

修复：补充 `celerybeat-schedule-*`。

### 5. 批量探测并发写 SQLite 导致锁表

给巡检任务加并发时，最初把 `probe_instance`（探测 + 写库）整个放进线程池，结果直接报错：

```
django.db.utils.OperationalError: database table is locked
```

所有回写失败，统计结果全是 0——任务「成功」返回但数据没更新，属于静默失效。

根因：SQLite 不支持多线程并发写。

修复：把「网络探测」与「数据库回写」拆成两个阶段。

- `ProbeService.probe_many()` —— 线程池并发探测，**只返回结果，不碰数据库**
- `ProbeService.apply_result()` —— 串行回写，单线程执行

补了两个回归测试锁住这个约束：

- `test_probe_all_handles_many_without_db_lock` —— 12 个实例并发探测，断言全部回写成功
- `test_probe_many_does_not_touch_database` —— 断言 `probe_many` 前后数据库状态完全一致

### 6. `bulk_update` 不触发 `auto_now`

批量轮换把 `updated_at` 放进了 `bulk_update` 的字段列表：

```python
DBInstance.objects.bulk_update(
    instances, ["password_encrypted", "last_rotated_at", "updated_at"]
)
```

但 `bulk_update` 不走 `Model.save()`，`auto_now` 不会触发，而对象上的 `updated_at` 又从未被赋值，导致写回的是旧值——**字段在列表里却不生效**，属于静默失效。

实测确认：

```
rotate_one 后 updated_at 是否变化: True    (走 save，正常)
bulk_update 后 updated_at 是否变化: False  (不走 save，失效)
```

修复：显式赋值 `instance.updated_at = now`。补了回归测试 `test_bulk_rotation_updates_updated_at`。

---

## 未验证 / 已知限制

诚实记录本次没有覆盖的部分：

1. **未等到真实的 00:00 / 12:00 / 每 30 分钟触发**。用 10 秒间隔的临时调度验证了 beat 触发机制，但 `0 0,12`、`0 0`、`*/30` 这些具体时刻没有实际等待。调度表解析结果已确认正确。
2. **探测演示数据全部返回 timeout**。演示数据是 `10.10.1.11` 这类内网地址，本机不可达。探测成功分支是用本地临时 TCP 监听（`127.0.0.1:15555`）验证的。
3. **未接入真实数据库连接验证密码可用性**。密码轮换只验证了「生成 → 加密 → 落库 → 解密」，没有用新密码去真实连接 MySQL/PostgreSQL。
4. **未验证多 worker 并发**。轮换任务在单 worker 下验证，多 worker 并发时的锁竞争未测试。
5. **认证未启用**。当前 `DEFAULT_PERMISSION_CLASSES` 是 `AllowAny`，便于演示；生产应改为 `IsAuthenticated`。
6. **`reveal-credential` 无二次鉴权**。当前仅记录日志，生产应加 OTP 或审批流。
7. **密钥轮换未实现**。`FIELD_ENCRYPTION_KEY` 更换后旧数据无法解密，生产需用 `MultiFernet` 平滑轮换。

---

## 复现步骤

```bash
# 1. 环境
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt

# 2. 配置（生成自己的密钥填入 FIELD_ENCRYPTION_KEY）
cp .env.example .env
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 3. 初始化
.venv/Scripts/python.exe manage.py migrate
.venv/Scripts/python.exe manage.py seed_demo

# 4. 启动 Web
.venv/Scripts/python.exe manage.py runserver
# 浏览器打开 http://127.0.0.1:8000/api/

# 5. 跑测试
.venv/Scripts/python.exe manage.py test

# 6. Celery（可选，需要 Redis）
docker run -d --name dim-redis -p 6379:6379 redis:7-alpine
.venv/Scripts/celery.exe -A config worker -l info -P solo   # 新终端
.venv/Scripts/celery.exe -A config beat -l info             # 新终端

# 7. 不等 Celery 也能验证周期任务
.venv/Scripts/python.exe manage.py rotate_credentials --dry-run
.venv/Scripts/python.exe manage.py rotate_credentials
.venv/Scripts/python.exe manage.py build_daily_stats --date 2026-12-17
```

详细的操作路径见 [USAGE.md](USAGE.md)。
