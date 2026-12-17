# 使用流程

面向第一次打开本工程的自己。按顺序走一遍，约 15 分钟能把 5 个考点全部验证完。

---

## 一、在 PyCharm 里打开

`File → Open` → 选 `E:\python\db-instance-manager` → 信任项目。

### 配置解释器（必须做，否则代码全标红）

`File → Settings → Project → Python Interpreter → Add Interpreter → Add Local Interpreter`

选 **Existing**，路径填：

```
E:\python\db-instance-manager\.venv\Scripts\python.exe
```

配好后 `django`、`rest_framework`、`celery` 的导入不再报红，右键能直接 Run 测试。

### 建议打开的两个窗口

- **Terminal**（`Alt+F12`）：所有命令在这里敲
- **Git**（`Alt+9`）：能看到 6 次提交，点开每条看提交信息里的设计说明

---

## 二、启动服务

在 PyCharm 的 Terminal 里（确认前面有 `(.venv)` 前缀）：

```bash
python manage.py runserver
```

看到这行就是成功了：

```
Starting development server at http://127.0.0.1:8000/
```

**如果报 `That port is already in use`**：说明 8000 被占了（你之前开过没关），换端口：

```bash
python manage.py runserver 8001
```

后面的地址相应改成 `127.0.0.1:8001`。

---

## 三、按考点逐条验证（核心部分）

打开 `http://127.0.0.1:8000/api/`，你会看到 4 个链接。下面每条都对应一个考点，**建议按顺序点，不要跳**。

### 考点 1：模型与关联关系

点 **`departments`** → 看到 3 个部门（基础架构部 / 数据平台部 / 业务研发部）。

点 **`clusters`** → 6 个集群，每条都带 `department_name`（跨一层外键）。

点 **`instances`** → 20 个实例，每条带 `cluster_name` **和** `department_name`（跨两层外键）。

> 这就是 Department → Cluster → DBInstance 的三级关系。

### 考点 2：CRUD 与 TCP 探测

**先看增删改查**：在 `instances` 页面底部有个表单，填：

| 字段 | 填什么 |
|---|---|
| cluster | 选任意一个（值是数字 ID） |
| name | `my-test` |
| host | `127.0.0.1` |
| port | `8000` |
| username | `root` |
| password | `abc12345` |

点 `POST` → 返回 `201`，响应里有 `id`，但**没有 password 字段**（这是设计，不是 bug）。

**再测探测**（重点）：在实例列表里点任意一条进入详情页，滚到页面最底部，会看到三个按钮：

- `POST /api/instances/{id}/probe/` ← **点这个**

如果这条实例的 host 是 `127.0.0.1`、port 是 `8000`（就是你自己），会返回：

```json
{"reachable": true, "latency_ms": 1.2, "error_code": null}
```

如果点的是演示数据（`10.10.1.11` 这类内网 IP），会返回：

```json
{"reachable": false, "error_code": "timeout", "error_message": "连接超时..."}
```

**两种结果都是正确的**，区别只是网络可达性。演示数据是内网地址，你机器上本来就不通。

### 考点 3：密码加密与 12 小时轮换

还是在实例详情页，点这两个按钮：

- `POST /api/instances/{id}/rotate-credential/` → 返回脱敏的新密码，如 `EC******oS`
- `POST /api/instances/{id}/reveal-credential/` → 返回 24 位明文密码

**证明是加密存储的**：在 PyCharm Terminal 里跑

```bash
python manage.py shell -c "from apps.instances.models import DBInstance; i=DBInstance.objects.first(); print(i.password_encrypted[:50]); print('长度', len(i.password_encrypted))"
```

看到 `gAAAAAB...` 开头的字符串，长度 100+，这就是 Fernet 密文。明文只有 24 位。

**看轮换调度配置**：

```bash
python manage.py shell -c "from config.celery import app; [print(k, '->', v['schedule']) for k,v in app.conf.beat_schedule.items()]"
```

输出 `0 0,12 * * *`，即每天 00:00 和 12:00 各跑一次。

**手动触发轮换**（不用等 12 小时）：

```bash
python manage.py rotate_credentials --dry-run   # 先看会命中几条
python manage.py rotate_credentials             # 真跑
```

刚轮换过的实例会被跳过，第二次执行会显示「扫描 0 条」——这是增量筛选在起作用。

### 附加：周期巡检（每 30 分钟）

第三个周期任务，会并发探测所有启用实例并回写状态。想手动触发：

```bash
python manage.py shell -c "from apps.instances.tasks import probe_all_instances; print(probe_all_instances.apply(kwargs={'limit': 20}).get())"
```

输出示例：

```
{'total': 20, 'reachable': 0, 'failed': 20, 'errors': 0, 'only_unprobed': False, 'max_workers': 16}
```

20 个内网地址全部不可达是正常的。跑完去 `instances` 页面看，`status` 会从 `unknown` 变成 `offline`。

注意这一步**不需要 Celery**，`.apply()` 是同步执行。要看真实异步执行，才需要起 Redis + worker。

### 考点 4：每日统计

点 **`stats`** → 看到 `2026-12-16` 的 6 条记录，每条是「部门 × 集群」的实例数量。

**手动重建某天统计**（不用等到 00:00）：

```bash
python manage.py build_daily_stats --date 2026-12-17
```

再刷新 `stats` 页面，会多出 2026-12-17 的 6 条。

**验证幂等**（重复跑不产生重复行）：再执行一次上面那条命令，输出会变成 `created=0 updated=6`，记录数还是 6 条。

### 考点 5：请求耗时中间件

**方法一（最简单）**：浏览器按 `F12` → `Network` → 刷新页面 → 点任意一个请求 → 看 `Response Headers`，能找到：

```
X-Request-Duration-Ms: 6.21
```

**方法二（命令行）**：

```bash
curl -i http://127.0.0.1:8000/api/instances/
```

响应头里同样有这个字段。

**关键验证**：访问一个不存在的地址 `http://127.0.0.1:8000/api/instances/999999/`，返回 404，但**响应头里仍然有耗时**。这说明中间件用 `try/finally` 覆盖了异常路径——很多实现只包正常路径，500 请求反而没有耗时数据。

---

## 四、Celery 真实运行（可选）

上面的验证全部不依赖 Celery，用管理命令就够了。如果面试要求「看到 Celery 真的在跑」，才需要这一步。

### 1. 启动 Redis

需要 Docker Desktop 已运行：

```bash
docker run -d --name dim-redis -p 6379:6379 redis:7-alpine
```

### 2. 启动 worker（新开一个 Terminal）

```bash
celery -A config worker -l info -P solo
```

> Windows 上必须加 `-P solo`，默认的 prefork 池不支持。

看到 `ready` 就是起来了。

### 3. 启动 beat（再开一个 Terminal）

```bash
celery -A config beat -l info
```

### 4. 观察

worker 窗口会打印任务执行日志。beat 窗口会打印「Sending due task...」。

想立刻看到效果，可以把 `config/celery.py` 里的调度临时改成每分钟跑一次：

```python
"schedule": crontab(minute="*"),   # 改完重启 beat
```

验证完记得改回来。

---

## 五、Django Admin 后台（可选）

想看可视化的数据管理界面，需要先建管理员账号（当前一个用户都没有）：

```bash
python manage.py createsuperuser
```

按提示填用户名、邮箱（可留空）、密码。然后访问 `http://127.0.0.1:8000/admin/` 登录。

能看到部门、集群、实例、统计四张表，可以直接增删改。**注意实例表里看不到密码字段**——我刻意在 admin 里排除了 `password_encrypted`，避免密文被直接复制走。

---

## 六、跑测试

```bash
python manage.py test
```

应该输出：

```
Ran 82 tests in 2.0s
OK
```

想看每个测试在验证什么：

```bash
python manage.py test -v 2
```

测试按考点分布在 `apps/instances/tests/` 下，7 个文件，每个文件名就是它负责的考点。

---

## 七、常见问题

**`python` 命令找不到 / 提示没装 django**
说明没激活虚拟环境。在 Terminal 里先执行：

```bash
.venv\Scripts\activate
```

前面出现 `(.venv)` 才对。或者直接用完整路径 `.venv\Scripts\python.exe manage.py runserver`。

**代码全标红，import 报错**
解释器没配好，回到第一节重配。

**`InvalidToken` / 解密失败**
`.env` 里的 `FIELD_ENCRYPTION_KEY` 被改过，旧数据解不开。重建数据：

```bash
python manage.py seed_demo --reset
```

**端口 8000 被占用**
换个端口 `python manage.py runserver 8001`。或者查谁占了：

```bash
netstat -ano | findstr :8000
```

**Celery 报 `Connection refused`**
Redis 没启动。先跑 `docker run` 那条命令，或者跳过 Celery，用管理命令验证。

**`docker` 命令报错 `cannot find the file`**
Docker Desktop 没运行，从开始菜单启动它，等托盘图标变绿再试。

---

## 八、提交前检查清单

- [ ] `.env` 没有被 git 跟踪（`git ls-files | findstr .env` 应该只出现 `.env.example`）
- [ ] `python manage.py test` 全绿
- [ ] 服务能正常启动，`/api/` 页面能打开
- [ ] `git status` 是干净的
- [ ] 推到 GitHub/Gitee 后，网页上看一眼仓库文件列表，确认没有 `.env`

---

## 九、演示时的建议话术

面试官让你演示时，按这个顺序讲，比逐个点页面更有说服力：

1. **先说架构**：「分四层，api 层只做 HTTP 转换，业务逻辑全在 services 层，因为探测、轮换、统计这三个能力各有 2 个调用方——HTTP 接口和 Celery 任务。」
2. **再点探测**：「这是同步接口，不是 Celery 任务。因为题目语义是即时查询，异步化会逼前端轮询。代价是会阻塞请求，所以超时强制 2.5 秒。」
3. **点轮换**：「返回的是脱敏值，明文要单独调 reveal 接口。数据库里存的是 Fernet 密文，不是明文也不是哈希——因为密码必须能还原出来真连数据库。」
4. **看统计**：「用 `update_or_create` 保证幂等，重跑不会产生重复行。默认统计昨天，因为 00:00 触发时统计今天等于统计空壳。」
5. **最后说中间件**：「访问一个 404 页面，响应头里也有耗时。因为用了 try/finally，否则最需要关注的错误请求反而没数据。」

这五点都在 README 的「关键设计说明」里有详细展开，被追问时直接翻。
