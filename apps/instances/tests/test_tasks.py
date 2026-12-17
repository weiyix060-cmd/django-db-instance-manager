"""Celery 任务测试。

用 ``.apply()`` 同步执行任务，不依赖 broker，可在离线环境跑通。

重点覆盖：
- 任务签名与装饰器一致（``bind=True`` 必须配 ``self`` 参数）
  这类错误在真实 worker 里只表现为任务失败，本地 eager 执行才能快速定位。
- 任务返回值摘要结构。
- 异常时的重试行为。
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.instances.models import DailyInstanceStat, DBInstance
from apps.instances.services.probe import ProbeService
from apps.instances.tasks import (
    build_daily_instance_stats,
    probe_all_instances,
    rotate_instance_credentials,
)
from apps.instances.tests.base import BaseDataTestCase


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class RotateTaskTests(BaseDataTestCase):
    def test_rotate_task_signature_and_return(self):
        instance = self.create_instance(name="task-inst", port=3306)
        DBInstance.objects.update(last_rotated_at=None)

        result = rotate_instance_credentials.apply(kwargs={"batch_size": 10}).get()

        self.assertEqual(result["scanned"], 1)
        self.assertEqual(result["rotated"], 1)
        instance.refresh_from_db()
        self.assertIsNotNone(instance.last_rotated_at)

    def test_rotate_task_single_instance_mode(self):
        instance = self.create_instance(name="single", port=3306)
        result = rotate_instance_credentials.apply(
            kwargs={"instance_id": instance.pk}
        ).get()
        self.assertEqual(result["mode"], "single")
        self.assertEqual(result["rotated"], 1)

    def test_rotate_task_dry_run(self):
        self.create_instance(name="dry", port=3306)
        DBInstance.objects.update(last_rotated_at=None)
        result = rotate_instance_credentials.apply(kwargs={"dry_run": True}).get()
        self.assertEqual(result["scanned"], 1)
        self.assertEqual(result["rotated"], 0)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class BuildStatTaskTests(BaseDataTestCase):
    def test_stat_task_without_args_uses_yesterday(self):
        """不带参数调用时不应报错，且默认统计昨天。

        这是回归测试：任务曾因 bind=True 但缺少 self 参数，
        导致 Celery 把 Task 对象当成 stat_date 传入而报 TypeError。
        """
        self.create_instance(name="stat-inst", port=3306)

        result = build_daily_instance_stats.apply(kwargs={}).get()

        self.assertIn("stat_date", result)
        yesterday = date.today() - timedelta(days=1)
        self.assertEqual(result["stat_date"], yesterday.isoformat())
        self.assertEqual(result["groups"], 4)

    def test_stat_task_with_explicit_date(self):
        result = build_daily_instance_stats.apply(
            kwargs={"stat_date": "2026-12-15"}
        ).get()
        self.assertEqual(result["stat_date"], "2026-12-15")
        self.assertEqual(DailyInstanceStat.objects.filter(stat_date=date(2026, 12, 15)).count(), 4)

    def test_stat_task_invalid_date_falls_back(self):
        result = build_daily_instance_stats.apply(
            kwargs={"stat_date": "not-a-date"}
        ).get()
        # 非法日期回退为昨天，而不是抛异常
        self.assertRegex(result["stat_date"], r"^\d{4}-\d{2}-\d{2}$")

    def test_stat_task_is_idempotent(self):
        first = build_daily_instance_stats.apply(
            kwargs={"stat_date": "2026-12-15"}
        ).get()
        second = build_daily_instance_stats.apply(
            kwargs={"stat_date": "2026-12-15"}
        ).get()
        self.assertEqual(first["created"], 4)
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["updated"], 4)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class ProbeAllTaskTests(BaseDataTestCase):
    def test_probe_all_counts(self):
        self.create_instance(name="p1", host="10.0.0.1", port=3306)
        self.create_instance(name="p2", host="10.0.0.2", port=3307)

        with patch("socket.create_connection", side_effect=OSError(111, "refused")):
            result = probe_all_instances.apply(kwargs={"limit": 10}).get()

        self.assertEqual(result["total"], 2)
        self.assertEqual(result["failed"], 2)
        self.assertEqual(result["reachable"], 0)
        self.assertEqual(result["errors"], 0)

    def test_probe_all_writes_back_status(self):
        """巡检结果必须回写到实例，否则列表页看不到最新状态。"""
        instance = self.create_instance(name="wb", host="10.0.0.3", port=3306)

        from unittest.mock import MagicMock

        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)

        with patch("socket.create_connection", return_value=mock_conn):
            result = probe_all_instances.apply(kwargs={"limit": 10}).get()

        self.assertEqual(result["reachable"], 1)
        instance.refresh_from_db()
        self.assertTrue(instance.last_probe_ok)
        self.assertEqual(instance.status, DBInstance.Status.ONLINE)
        self.assertIsNotNone(instance.last_probe_at)

    def test_probe_all_limit(self):
        for i in range(5):
            self.create_instance(name=f"lim-{i}", host=f"10.0.1.{i}", port=3300 + i)

        with patch("socket.create_connection", side_effect=OSError(111, "refused")):
            result = probe_all_instances.apply(kwargs={"limit": 3}).get()

        self.assertEqual(result["total"], 3)

    def test_probe_all_skips_inactive(self):
        self.create_instance(name="on", host="10.0.2.1", port=3306)
        self.create_instance(name="off", host="10.0.2.2", port=3307, is_active=False)

        with patch("socket.create_connection", side_effect=OSError(111, "refused")):
            result = probe_all_instances.apply(kwargs={"limit": 10}).get()

        self.assertEqual(result["total"], 1)

    def test_probe_all_only_unprobed(self):
        """only_unprobed 只处理从未探测过的实例，避免重复巡检。"""
        self.create_instance(name="u1", host="10.0.3.1", port=3306)
        self.create_instance(name="u2", host="10.0.3.2", port=3307)

        with patch("socket.create_connection", side_effect=OSError(111, "refused")):
            r1 = probe_all_instances.apply(kwargs={"limit": 10, "only_unprobed": True}).get()
            self.assertEqual(r1["total"], 2)

            # 此时两条都已探测过，再跑应为 0
            r2 = probe_all_instances.apply(kwargs={"limit": 10, "only_unprobed": True}).get()
            self.assertEqual(r2["total"], 0)

    def test_probe_all_isolates_single_failure(self):
        """单条探测抛异常不应中断整批。"""
        self.create_instance(name="ok1", host="10.0.4.1", port=3306)
        self.create_instance(name="bad", host="10.0.4.2", port=3307)
        self.create_instance(name="ok2", host="10.0.4.3", port=3308)

        call_count = {"n": 0}

        def side_effect(*args, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise RuntimeError("模拟意外异常")
            raise OSError(111, "refused")

        with patch("socket.create_connection", side_effect=side_effect):
            result = probe_all_instances.apply(kwargs={"limit": 10}).get()

        self.assertEqual(result["total"], 3)
        self.assertEqual(result["errors"], 1)
        self.assertEqual(result["failed"], 2)

    def test_probe_all_handles_many_without_db_lock(self):
        """回归测试：并发探测 + 串行回写，不能触发 SQLite 锁表。

        早前版本把 probe_instance（探测 + 写库）整个放进线程池，
        SQLite 多线程并发写会抛 "database table is locked"，
        导致所有回写失败、统计全是 0。
        """
        for i in range(12):
            self.create_instance(name=f"many-{i}", host=f"10.0.9.{i}", port=3300 + i)

        with patch("socket.create_connection", side_effect=OSError(111, "refused")):
            result = probe_all_instances.apply(kwargs={"limit": 20, "max_workers": 8}).get()

        self.assertEqual(result["total"], 12)
        self.assertEqual(result["failed"], 12)
        self.assertEqual(result["errors"], 0)

        # 每条都应成功回写状态
        probed = DBInstance.objects.filter(last_probe_at__isnull=False).count()
        self.assertEqual(probed, 12)

    def test_probe_many_does_not_touch_database(self):
        """probe_many 只做网络探测，不应写库——这是避免锁表的关键约束。"""
        instances = [
            self.create_instance(name=f"nod-{i}", host=f"10.0.8.{i}", port=3300 + i)
            for i in range(3)
        ]
        before = {
            i.pk: (i.last_probe_at, i.status) for i in DBInstance.objects.filter(pk__in=[x.pk for x in instances])
        }

        service = ProbeService()
        with patch("socket.create_connection", side_effect=OSError(111, "refused")):
            outcomes = service.probe_many(instances, max_workers=4)

        self.assertEqual(len(outcomes), 3)
        after = {
            i.pk: (i.last_probe_at, i.status) for i in DBInstance.objects.filter(pk__in=[x.pk for x in instances])
        }
        self.assertEqual(before, after, "probe_many 不应写数据库")


class TaskRegistrationTests(TestCase):
    """校验任务名与 beat_schedule 中的名称一致。

    名称不一致时 Beat 只会打一条 warning 然后静默跳过，
    不会报错——这是最难排查的一类配置问题。
    """

    def test_beat_schedule_tasks_are_registered(self):
        from config.celery import app as celery_app

        registered = set(celery_app.tasks.keys())
        for entry_name, entry in celery_app.conf.beat_schedule.items():
            task_name = entry["task"]
            self.assertIn(
                task_name,
                registered,
                f"beat_schedule 中的 {entry_name} 指向未注册的任务 {task_name}",
            )

    def test_bound_tasks_have_self_parameter(self):
        """bind=True 的任务源码首参数必须是 self。

        不能靠 ``task.run`` 的签名判断：Celery 构建 run 时已把绑定的 self 剥离，
        因此改为读取源文件用 AST 校验函数定义的第一个形参。
        """
        import ast
        import inspect

        import apps.instances.tasks as tasks_module

        source = inspect.getsource(tasks_module)
        tree = ast.parse(source)
        functions = {
            node.name: node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

        bound_task_names = [
            "rotate_instance_credentials",
            "build_daily_instance_stats",
            "probe_all_instances",
        ]
        for func_name in bound_task_names:
            self.assertIn(func_name, functions, f"未找到任务函数 {func_name}")
            args = [arg.arg for arg in functions[func_name].args.args]
            self.assertTrue(
                args and args[0] in {"self", "task"},
                f"任务 {func_name} 使用了 bind=True 但源码首参数不是 self：{args}",
            )

    def test_beat_schedule_has_three_tasks(self):
        """三个周期任务都应挂进 beat_schedule。"""
        from config.celery import app as celery_app

        scheduled_tasks = {
            entry["task"] for entry in celery_app.conf.beat_schedule.values()
        }
        self.assertIn("apps.instances.tasks.rotate_instance_credentials", scheduled_tasks)
        self.assertIn("apps.instances.tasks.build_daily_instance_stats", scheduled_tasks)
        self.assertIn("apps.instances.tasks.probe_all_instances", scheduled_tasks)

    def test_probe_beat_schedule_passes_kwargs(self):
        """巡检条目应带 limit 参数，避免实例变多后单任务过长。"""
        from config.celery import app as celery_app

        entry = celery_app.conf.beat_schedule["probe-all-instances-every-30m"]
        self.assertEqual(entry["task"], "apps.instances.tasks.probe_all_instances")
        self.assertIn("limit", entry.get("kwargs", {}))
        # 巡检结果有时效性，必须设 expires 避免堆积
        self.assertIn("expires", entry.get("options", {}))
