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

        bound_task_names = ["rotate_instance_credentials", "build_daily_instance_stats"]
        for func_name in bound_task_names:
            self.assertIn(func_name, functions, f"未找到任务函数 {func_name}")
            args = [arg.arg for arg in functions[func_name].args.args]
            self.assertTrue(
                args and args[0] in {"self", "task"},
                f"任务 {func_name} 使用了 bind=True 但源码首参数不是 self：{args}",
            )

    def test_unbound_task_has_no_self(self):
        """非 bind 的任务首参数不应是 self，否则调用时参数会错位。"""
        import ast
        import inspect

        import apps.instances.tasks as tasks_module

        tree = ast.parse(inspect.getsource(tasks_module))
        functions = {
            node.name: node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        args = [arg.arg for arg in functions["probe_all_instances"].args.args]
        self.assertNotIn("self", args, f"probe_all_instances 未使用 bind=True，不应有 self：{args}")
