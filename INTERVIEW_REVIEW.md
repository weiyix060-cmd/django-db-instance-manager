# 面试复习清单（针对他人反馈的短板）

基于一位候选人的真实面试反馈整理。核心思路：**每个短板都用你自己的项目来补**，因为面试官更信"我做过"，不是"我看过"。

---

## 零、先看清这份反馈透露了什么

三个关键信息：

1. **有现场手写代码环节**。那个候选人"写不出来"，不是不会算法，是**不熟 Python 的字符串/列表方法**。这类题考的是 API 熟练度，不是智商。
2. **ORM 是重灾区**。原生 SQL 会写、ORM 写不出来——说明只会背概念，没真正用过。**这是你最容易反超的地方**，因为你项目里有真实用例。
3. **Redis 只停在"知道名词"**。能说出穿透/击穿/雪崩，但说不出解决方案。面试官一听就知道是背的。

对照你自己：
- 你的项目有 ORM 分组聚合 → Django ORM 这题你能答
- 你的项目有 3 个 Celery 任务 → Celery 这题你能答
- 你的项目有 Dockerfile + docker-compose → Docker 能答一半
- **Redis 解决方案和手写代码题，需要突击**

---

## 一、Python 笔试题（最优先，因为是现场写）

### 必须背下来的方法

**字符串：**

```python
s.upper()        # 全部大写      "abc" -> "ABC"
s.lower()        # 全部小写      "ABC" -> "abc"
s.capitalize()   # 首字母大写，其余小写  "hELLO" -> "Hello"
s.title()        # 每个单词首字母大写    "hello world" -> "Hello World"
s.swapcase()     # 大小写互换    "AbC" -> "aBc"
s.strip()        # 去两端空白
s.split(',')     # 按分隔符切分 -> list
'-'.join(lst)    # 拼接
s.replace('a','b')
s.startswith('x') / s.endswith('x')
s.find('x')      # 找不到返回 -1
s.count('x')
s.isdigit() / s.isalpha() / s.isalnum()
```

**列表：**

```python
lst.append(x) / lst.extend([...]) / lst.insert(i, x)
lst.pop() / lst.remove(x)
lst.sort() / sorted(lst)        # 前者原地改，后者返回新列表
lst.reverse() / reversed(lst)
len(lst) / sum(lst) / max(lst) / min(lst)
```

**去重的三种写法（必背）：**

```python
# 1. 简单去重，不保序（最快）
list(set(lst))

# 2. 去重且保持原顺序（推荐，笔试题最常考）
list(dict.fromkeys(lst))

# 3. 手动实现，展示思路
seen = set()
result = []
for x in lst:
    if x not in seen:
        seen.add(x)
        result.append(x)
```

### 高频笔试题（自己动手写一遍）

**题 1：字符串去重并保持顺序**

```python
def dedup_string(s: str) -> str:
    return ''.join(dict.fromkeys(s))

# dedup_string("hello") -> "helo"
```

**题 2：统计字符出现次数**

```python
from collections import Counter

def char_count(s: str) -> dict:
    return dict(Counter(s))

# char_count("hello") -> {'h':1, 'e':1, 'l':2, 'o':1}
```

**题 3：大小写转换（反馈里考的就是这类）**

```python
# 题目：把字符串里所有大写转小写，小写转大写
def swap_case(s: str) -> str:
    return s.swapcase()

# 手写版（如果要求不能用内置）
def swap_case_manual(s: str) -> str:
    result = []
    for ch in s:
        if ch.isupper():
            result.append(ch.lower())
        elif ch.islower():
            result.append(ch.upper())
        else:
            result.append(ch)
    return ''.join(result)
```

**题 4：首字母大写，其余小写**

```python
def normalize(s: str) -> str:
    return s.capitalize()

# 或者每个单词都处理
def normalize_words(s: str) -> str:
    return s.title()
```

**题 5：找出第一个不重复的字符**

```python
from collections import Counter

def first_unique(s: str) -> str:
    counts = Counter(s)
    for ch in s:
        if counts[ch] == 1:
            return ch
    return ''

# first_unique("aabbc") -> 'c'
```

**题 6：判断回文（忽略大小写和空格）**

```python
def is_palindrome(s: str) -> bool:
    cleaned = ''.join(ch.lower() for ch in s if ch.isalnum())
    return cleaned == cleaned[::-1]

# is_palindrome("A man, a plan, a canal: Panama") -> True
```

**题 7：列表去重并排序**

```python
def dedup_sorted(lst: list) -> list:
    return sorted(set(lst))
```

### 写代码时的加分动作

1. **写类型注解**：`def f(s: str) -> str:` 面试官会觉得你专业
2. **写 docstring 或注释**：说明思路
3. **先说思路再写代码**：「我的思路是先用 dict.fromkeys 去重保序，然后...」
4. **考虑边界**：空字符串、None、特殊字符，主动说一句「这里要判空」

---

## 二、Python 基础：深拷贝浅拷贝

那个候选人这题写出来了，说明不难。但你要能说清**为什么**。

### 核心区别

| | 浅拷贝 | 深拷贝 |
|---|---|---|
| 方法 | `copy.copy(x)`、`x[:]`、`list(x)`、`x.copy()` | `copy.deepcopy(x)` |
| 行为 | 只复制外层，内层还是同一个对象引用 | 递归复制所有层级 |
| 改内层 | **原对象也变** | 原对象不变 |

### 代码示例

```python
import copy

original = [1, 2, [3, 4]]

shallow = copy.copy(original)
shallow[2].append(5)
print(original)   # [1, 2, [3, 4, 5]]  ← 原对象被改了！

original = [1, 2, [3, 4]]
deep = copy.deepcopy(original)
deep[2].append(5)
print(original)   # [1, 2, [3, 4]]     ← 原对象没变
```

### 面试可能追问

**Q：`a = b` 是拷贝吗？**
> 不是，是引用。`a is b` 返回 True，改 a 就是改 b。

**Q：`[1,2,3]` 用 `[:]` 是深拷贝还是浅拷贝？**
> 浅拷贝。但因为元素是不可变的 int，所以表现得像深拷贝。如果元素是列表就不一样了。

**Q：为什么 Django 的 `QuerySet` 不用深拷贝？**
> QuerySet 是惰性的，每次查询返回新对象，不存在共享可变状态的问题。

---

## 三、Python 基础：装饰器

### 标准写法（背这个模板）

```python
import functools

def timer(func):
    @functools.wraps(func)          # 保留原函数的名字和文档
    def wrapper(*args, **kwargs):
        # 前置逻辑
        result = func(*args, **kwargs)
        # 后置逻辑
        return result
    return wrapper


@timer
def my_func():
    pass
```

### 带参数的装饰器（三层嵌套）

```python
def retry(times=3):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for i in range(times):
                try:
                    return func(*args, **kwargs)
                except Exception:
                    if i == times - 1:
                        raise
        return wrapper
    return decorator


@retry(times=3)
def unstable():
    pass
```

### 关键点（面试会追问）

**Q：为什么要用 `functools.wraps`？**
> 不加的话，`my_func.__name__` 会变成 `wrapper`，文档也丢了。`wraps` 把原函数的元信息复制过来。

**Q：`*args, **kwargs` 是干什么的？**
> 让装饰器能适配任意签名的函数。`*args` 收位置参数成元组，`**kwargs` 收关键字参数成字典。

**Q：装饰器的执行顺序？**

```python
@a
@b
def f(): pass

# 等价于 f = a(b(f))
# 调用时：a 的前置 -> b 的前置 -> f -> b 的后置 -> a 的后置
```

### 你的项目里就有装饰器（这是加分点）

```python
@shared_task(name="...", bind=True, max_retries=3)   # Celery 任务装饰器
@action(detail=True, methods=["post"])                # DRF 路由装饰器
@admin.register(Department)                           # Django Admin 注册
@staticmethod / @property / @classmethod
```

面试时可以主动说：「我项目里 Celery 的 `@shared_task`、DRF 的 `@action` 都是装饰器，本质是把函数包装一层，加上额外行为。」

---

## 四、Django ORM 的 group by（**最重要，重点突破**）

那个候选人「原生 SQL 会写，ORM 写不出来」。这个差距很典型——**会 SQL 但不会翻译成 ORM**。

### 核心公式（背下来）

```python
Model.objects.values('分组字段').annotate(聚合别名=聚合函数('字段'))
```

**`values()` 在前 = GROUP BY，`annotate()` 在后 = SELECT 聚合列。顺序不能反。**

### 对照表：SQL → ORM

| 原生 SQL | Django ORM |
|---|---|
| `SELECT COUNT(*) FROM t` | `Model.objects.count()` |
| `SELECT dept_id, COUNT(*) FROM t GROUP BY dept_id` | `Model.objects.values('dept_id').annotate(c=Count('id'))` |
| `SELECT dept_id, SUM(amount) ... GROUP BY dept_id` | `.values('dept_id').annotate(s=Sum('amount'))` |
| `SELECT dept_id, AVG(x) ... GROUP BY dept_id` | `.values('dept_id').annotate(a=Avg('x'))` |
| `SELECT dept_id, MAX(x) ... GROUP BY dept_id` | `.values('dept_id').annotate(m=Max('x'))` |
| `WHERE ... GROUP BY ...` | `.filter(...).values(...).annotate(...)` |
| `GROUP BY ... HAVING COUNT(*) > 5` | `.values(...).annotate(c=Count('id')).filter(c__gt=5)` |

**注意最后一条**：HAVING 用 `filter()` 写在 `annotate()` 之后。

### 你的项目里的真实例子（直接用这个答）

需求：按「部门 × 集群」统计实例数量，还要统计其中启用的有多少。

```python
from django.db.models import Count, Q

rows = (
    Cluster.objects
    .values("department_id", "id")          # GROUP BY department_id, id
    .annotate(
        total=Count("instances", distinct=True),
        active=Count(
            "instances",
            filter=Q(instances__is_active=True),   # 条件聚合
            distinct=True,
        ),
    )
    .order_by("department_id", "id")
)
```

对应的原生 SQL 大概长这样：

```sql
SELECT cluster.department_id,
       cluster.id,
       COUNT(DISTINCT instance.id) AS total,
       COUNT(DISTINCT CASE WHEN instance.is_active THEN instance.id END) AS active
FROM cluster
LEFT JOIN instance ON instance.cluster_id = cluster.id
GROUP BY cluster.department_id, cluster.id
ORDER BY cluster.department_id, cluster.id;
```

### 反过来的坑（面试官爱问）

**Q：`values().annotate()` 和 `annotate().values()` 有什么区别？**

```python
# 正确：GROUP BY dept_id
Model.objects.values('dept_id').annotate(c=Count('id'))
# SQL: SELECT dept_id, COUNT(id) FROM t GROUP BY dept_id

# 错误：不会分组，只是给每行加个注解再取字段
Model.objects.annotate(c=Count('id')).values('dept_id')
# SQL: SELECT dept_id FROM t   （聚合结果被丢掉了）
```

**记住口诀：先 values 后 annotate 才是分组。**

**Q：`Count('id')` 和 `Count('*')` 有区别吗？**
> Django 里用 `Count('id')` 或 `Count('*')`（后者要 `from django.db.models import Count` 配合 `Count("*")`）。`Count('字段')` 不统计 NULL，`Count('*')` 统计所有行。

**Q：怎么统计关联表数量？**
> 反向关系用 `Count('关联名')`，比如 `Cluster.objects.annotate(c=Count('instances'))`。注意要加 `distinct=True` 防止 JOIN 导致的重复计数。

**Q：`aggregate()` 和 `annotate()` 区别？**

```python
# aggregate: 整个查询集汇总成一个 dict
Model.objects.aggregate(total=Count('id'))
# {'total': 100}

# annotate: 给每一行加一个字段
Model.objects.values('dept').annotate(total=Count('id'))
# [{'dept': 'A', 'total': 50}, {'dept': 'B', 'total': 50}]
```

### 练习：自己翻译这几条

```sql
-- 1. 每个部门的实例总数
SELECT department_id, COUNT(*) FROM instance GROUP BY department_id;

-- 2. 每个集群的平均端口号
SELECT cluster_id, AVG(port) FROM instance GROUP BY cluster_id;

-- 3. 实例数超过 3 的集群
SELECT cluster_id, COUNT(*) FROM instance GROUP BY cluster_id HAVING COUNT(*) > 3;
```

答案：

```python
# 1
DBInstance.objects.values('cluster__department_id').annotate(total=Count('id'))

# 2
DBInstance.objects.values('cluster_id').annotate(avg_port=Avg('port'))

# 3
DBInstance.objects.values('cluster_id').annotate(c=Count('id')).filter(c__gt=3)
```

---

## 五、Celery（你不熟，但项目里有，重点补）

### 一句话说清架构

```
Django 业务代码 --delay()--> Broker(Redis) --> Worker 执行任务
                                  ↑
                            Beat 定时投递
```

三个角色：
- **Broker**：消息队列，存待执行的任务（Redis / RabbitMQ）
- **Worker**：真正干活的进程，从 broker 取任务执行
- **Beat**：定时器，到点往 broker 投任务

### 最小可用配置

```python
# config/celery.py
from celery import Celery
from celery.schedules import crontab

app = Celery("myproject")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

app.conf.beat_schedule = {
    "every-12-hours": {
        "task": "apps.xxx.tasks.my_task",
        "schedule": crontab(minute=0, hour="0,12"),
    },
}
```

```python
# config/__init__.py
from .celery import app as celery_app
__all__ = ("celery_app",)
```

```python
# settings.py
CELERY_BROKER_URL = "redis://127.0.0.1:6379/0"
CELERY_RESULT_BACKEND = "redis://127.0.0.1:6379/1"
CELERY_TIMEZONE = "Asia/Shanghai"
```

```python
# apps/xxx/tasks.py
from celery import shared_task

@shared_task
def my_task(x):
    return x * 2
```

### 启动命令

```bash
celery -A config worker -l info          # Linux/Mac
celery -A config worker -l info -P solo  # Windows 必须加 -P solo
celery -A config beat -l info            # 定时调度
```

### 必答的 6 个问题

**Q1：Celery 有什么用？**
> 把耗时操作从请求链路里剥离。比如发邮件、生成报表、调用大模型。用户不用等，接口立即返回。

**Q2：`delay()` 和 `apply_async()` 区别？**
> `delay` 是 `apply_async` 的简写，只能传位置参数。需要指定 `countdown`、`eta`、`queue` 时用 `apply_async`。

**Q3：任务失败会重试吗？**
> 默认不会。要显式配 `max_retries` 和 `autoretry_for`，或者手动 `self.retry()`。
> **重试的前提是任务幂等**，否则会重复执行产生脏数据。

**Q4：怎么保证任务不重复执行（幂等）？**
> 三个办法：
> 1. 数据库唯一约束 + `update_or_create`
> 2. Redis 存任务 ID 做去重
> 3. 业务上加状态机，已完成的跳过
>
> 我项目里用的是第一种——统计表有 `(日期, 部门, 集群)` 唯一约束，重跑只会更新不会新增。

**Q5：`acks_late` 是什么？**
> 默认 worker 收到任务就 ack（确认），如果执行中崩溃，任务就丢了。
> `acks_late=True` 改成执行完才 ack，worker 挂了任务会重新投递。**代价是可能重复执行，所以必须幂等。**

**Q6：Beat 能起多个吗？**
> **不能。** 多个 Beat 会重复投递任务。生产环境只起一个，或者用 `django-celery-beat` 配数据库锁。

### 你的项目里的三个任务（直接说）

| 任务 | 调度 | 作用 |
|---|---|---|
| `rotate_instance_credentials` | `0 0,12 * * *` | 每 12 小时轮换密码 |
| `build_daily_instance_stats` | `0 0 * * *` | 每天 0 点统计 |
| `probe_all_instances` | `*/30 * * * *` | 每 30 分钟巡检 |

面试可以这么说：「我项目里三个周期任务，都是 `@shared_task`，用 `beat_schedule` 硬编码调度。轮换和统计都是幂等的，因为用了唯一约束 + `update_or_create`，所以重试安全。」

---

## 六、Docker（能答一半，补配置部分）

### Dockerfile 每条指令在干什么

```dockerfile
FROM python:3.12-slim          # 基础镜像，slim 是精简版
ENV PYTHONUNBUFFERED=1         # 日志不缓冲，能实时输出
WORKDIR /app                   # 工作目录
COPY requirements.txt .        # 先只拷依赖清单
RUN pip install -r requirements.txt   # 装依赖（这一步会被缓存）
COPY . .                       # 再拷全部代码
EXPOSE 8000                    # 声明端口（只是文档作用）
CMD ["python", "manage.py", "runserver"]  # 启动命令
```

### 关键点：为什么先 COPY requirements.txt 再 COPY . 

**这是面试高频题。**

> Docker 的层缓存机制：每条指令生成一层，某层没变就复用缓存。
> 如果先 `COPY . .` 再装依赖，**改任何一行代码都会让缓存失效**，每次都要重新装依赖（几分钟）。
> 先拷 `requirements.txt` 装依赖，只要依赖没变，这层就一直命中缓存。改代码只重跑最后两层（几秒）。

### 你的 Dockerfile 有个真实问题（面试可能被问）

```dockerfile
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
```

**`runserver` 是开发服务器，不能上生产。** 面试官如果懂行会直接指出来。

正确做法：

```dockerfile
RUN pip install gunicorn
CMD ["gunicorn", "config.wsgi:application", "-b", "0.0.0.0:8000", "-w", "4"]
```

如果被问到，这样答：

> 「我 Dockerfile 里为了演示方便用了 `runserver`，生产必须换 gunicorn。`runserver` 是单进程、无并发处理、有安全风险，官方明确说不能用于生产。gunicorn 是 WSGI 服务器，可以起多 worker 进程，配合 nginx 做反向代理。」

### docker-compose 是干什么的

> 一条命令启动多个容器，并管理它们之间的网络和依赖关系。

```yaml
services:
  redis:
    image: redis:7-alpine
    healthcheck:              # 健康检查，确保真起来了
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      retries: 5

  web:
    build: .                  # 用当前目录的 Dockerfile 构建
    ports:
      - "8000:8000"           # 宿主机端口:容器端口
    depends_on:
      redis:
        condition: service_healthy   # 等 redis 健康了再启动
    environment:
      CELERY_BROKER_URL: redis://redis:6379/0   # 注意主机名是服务名
```

### 必答问题

**Q：容器之间怎么通信？**
> 同一个 compose 网络内，用**服务名**当主机名。比如 web 连 redis 用 `redis:6379`，不是 `localhost:6379`。

**Q：`COPY . .` 会把 `.venv` 也拷进去吗？**
> 会，除非有 `.dockerignore`。**我的项目缺这个文件**，应该补上：

```
.venv
__pycache__
*.pyc
.git
db.sqlite3
.env
```

**Q：镜像和容器的区别？**
> 镜像是模板（只读），容器是镜像的运行实例。类比：类是镜像，对象是容器。

**Q：`docker ps` 和 `docker ps -a` 区别？**
> 前者只看运行中的，后者包含已停止的。

**Q：怎么看容器日志？**
> `docker logs -f <容器名>`，`-f` 是持续跟踪。

---

## 七、Redis 三大问题（概念会，**必须补解决方案**）

这是那个候选人最大的失分点——能说名词，说不出怎么办。

### 缓存穿透

**是什么**：查一个**数据库里也不存在**的数据，缓存永远不命中，每次都打到数据库。

> 典型场景：攻击者用随机 ID 疯狂请求。

**怎么解决**（两个方案，说全）：

1. **缓存空值**：查不到也缓存一个 `null`，TTL 设短一点（比如 60 秒）。
   - 优点：实现简单
   - 缺点：大量随机 ID 会占满缓存

2. **布隆过滤器**：把所有存在的 key 放进过滤器，请求先过一遍，不存在直接返回。
   - 优点：内存占用极小，能挡住绝大多数无效请求
   - 缺点：有误判率（说存在但实际不存在），且不能删除元素

**代码示意**：

```python
def get_instance(instance_id):
    key = f"instance:{instance_id}"
    cached = redis.get(key)
    if cached is not None:
        return cached

    data = DBInstance.objects.filter(id=instance_id).first()
    if data is None:
        redis.setex(key, 60, "NULL")   # 缓存空值，防穿透
        return None

    redis.setex(key, 300, serialize(data))
    return data
```

### 缓存击穿

**是什么**：某个**热点 key 突然过期**，瞬间大量请求同时打到数据库。

> 注意区别：穿透是查不存在的数据，击穿是查存在但缓存刚过期的热点数据。

**怎么解决**（两个方案）：

1. **互斥锁**：只让一个请求去查数据库，其他请求等待。
   - 优点：保证一致性
   - 缺点：其他请求要等，吞吐降低

2. **逻辑过期**：key 不设 TTL，value 里存一个过期时间字段。发现逻辑过期后，**异步**去刷新，其他请求继续返回旧数据。
   - 优点：不阻塞请求
   - 缺点：短时间内数据是旧的

**互斥锁代码**：

```python
def get_hot_data(key):
    cached = redis.get(key)
    if cached:
        return cached

    # 抢锁，NX 表示不存在才设置
    lock_key = f"lock:{key}"
    if redis.set(lock_key, "1", nx=True, ex=10):
        try:
            data = query_db()
            redis.setex(key, 300, serialize(data))
            return data
        finally:
            redis.delete(lock_key)
    else:
        # 没抢到锁，短暂等待后重试
        time.sleep(0.1)
        return get_hot_data(key)
```

### 缓存雪崩

**是什么**：**大量 key 同时过期**，或者 Redis 整体宕机，所有请求涌向数据库。

**怎么解决**（三个方案）：

1. **TTL 加随机值**：避免同一时刻集中过期。
   ```python
   ttl = 300 + random.randint(0, 60)   # 300~360 秒之间
   redis.setex(key, ttl, value)
   ```

2. **多级缓存**：本地缓存（进程内）+ Redis，Redis 挂了还有本地兜底。

3. **熔断降级**：监控数据库压力，超过阈值直接返回兜底数据或友好提示，保护数据库不被打死。

### 三者对比（面试时这样总结，显得清楚）

| | 触发条件 | 数据是否存在 | 核心解法 |
|---|---|---|---|
| 穿透 | 查不存在的数据 | 不存在 | 缓存空值 / 布隆过滤器 |
| 击穿 | 单个热点 key 过期 | 存在 | 互斥锁 / 逻辑过期 |
| 雪崩 | 大量 key 同时过期 | 存在 | TTL 随机 / 多级缓存 / 熔断 |

**一句话记忆**：穿透是"查不到"，击穿是"一个过期"，雪崩是"一起过期"。

### 顺带准备：一致性

**Q：缓存和数据库怎么保证一致？**

> 最常用 **Cache Aside（旁路缓存）**：
> - 读：先读缓存，没有就读库再写缓存
> - 写：**先更新数据库，再删除缓存**（不是更新缓存）
>
> 为什么删不是更新？因为并发下更新缓存容易产生脏数据。删了下次读自然重建。
>
> 极端情况仍有不一致（删缓存失败），要求高就上**延迟双删**（更新库 → 删缓存 → 延迟 500ms 再删一次）或者**订阅 binlog** 异步删。

---

## 八、复习优先级（按投入产出排序）

| 优先级 | 内容 | 为什么 | 时间 |
|---|---|---|---|
| **P0** | 手写代码题（去重、大小写、字符统计） | 现场写，写不出直接挂 | 2 小时 |
| **P0** | Django ORM group by 翻译 | 反馈里明确失分，你项目有现成例子 | 1.5 小时 |
| **P1** | Redis 三兄弟解决方案 | 概念会但说不出解法=没会 | 1 小时 |
| **P1** | Celery 六个必答题 | 你不熟，但项目里有，答出来是加分 | 1 小时 |
| **P2** | Docker 配置细节 | 能答一半，补齐缓存层和 gunicorn | 40 分钟 |
| **P2** | 深拷贝浅拷贝 + 装饰器 | 你已会，过一遍模板即可 | 30 分钟 |

---

## 九、面试时的策略建议

**1. 主动承认边界，但立刻给出方向**

不会的时候不要说"不知道"，说：

> 「这块我了解得不深，我理解是 XXX，具体实现我回去补一下。」

比硬编强得多。面试官看重的是**学习能力**，不是全知。

**2. 把话题往你项目上引**

被问 ORM，答完基础后加一句：

> 「我项目里正好有个按部门 × 集群分组的统计，用的是 `values().annotate(Count())`，还带条件聚合。要不要我说下这个场景？」

**这样就从"背概念"变成"讲实践"。**

**3. 手写代码先讲思路**

不要直接闷头写。先说：

> 「我的思路是用 dict.fromkeys 去重，因为它能保持顺序，set 不行。然后遍历处理大小写。最后 join 回去。」

面试官听到思路清晰，就算代码有笔误也会给分。

**4. 反馈里那个候选人的教训**

他被评价「缺乏项目经验，处在概念阶段」。**你的破局点就是笔试项目**——它是真实的、能跑的、有测试的。所有概念题都往这上面挂。

---

## 十、今晚能立刻做的三件事

1. **把上面 7 道笔试题手写一遍**（不看答案，用纸或记事本）
2. **默写 ORM group by 公式**，然后写出你那三个统计场景对应的 ORM
3. **把 Redis 三兄弟的解决方案各写一遍**，重点记「互斥锁」和「布隆过滤器」怎么用

---

## 附：你的项目能直接回答的问题清单

面试时如果被问到下面这些，直接说项目里的实现：

| 被问 | 你的答案 |
|---|---|
| ORM 分组聚合 | `Cluster.objects.values(...).annotate(Count(...))`，带 `filter=Q(...)` 条件聚合 |
| Celery 周期任务 | 三个任务，`beat_schedule` 硬编码，crontab 表达式 |
| 任务幂等 | 唯一约束 + `update_or_create`，实测重跑 `created=0, updated=6` |
| N+1 优化 | `select_related('cluster', 'cluster__department')`，不加要发 41 条 SQL |
| Docker 层缓存 | Dockerfile 先 COPY requirements 再 COPY 代码 |
| 装饰器 | `@shared_task`、`@action`、`@admin.register` |
| 中间件 | 自定义耗时中间件，放最外层，`try/finally` 保证异常也记录 |
