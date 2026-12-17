"""Celery 应用与 Beat 周期调度表。

设计要点：
1. Beat 调度硬编码在 ``beat_schedule``，不引入 django-celery-beat，
   减少依赖与迁移；生产环境若需动态调整，可替换为数据库调度。
2. 任务使用 ``crontab`` / ``timedelta`` 表达，时区继承 Django 的 TIME_ZONE。
3. worker 与 beat 分进程运行，部署时需分别启动。
"""

import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("db_instance_manager")

# 所有以 CELERY_ 开头的 Django 配置都会成为 Celery 配置项
app.config_from_object("django.conf:settings", namespace="CELERY")

# 自动发现各 app 下的 tasks.py
app.autodiscover_tasks()


# ---------------------------------------------------------------------------
# 周期任务调度表
# ---------------------------------------------------------------------------
app.conf.beat_schedule = {
    # 每 12 小时轮换一次实例密码（00:00 与 12:00）
    "rotate-instance-credentials-every-12h": {
        "task": "apps.instances.tasks.rotate_instance_credentials",
        "schedule": crontab(minute=0, hour="0,12"),
        "options": {"expires": 3600 * 6},
    },
    # 每天 00:00 按部门 × 集群统计实例数量
    "build-daily-instance-stats": {
        "task": "apps.instances.tasks.build_daily_instance_stats",
        "schedule": crontab(minute=0, hour=0),
        "options": {"expires": 3600 * 6},
    },
    # 每 30 分钟巡检一次全部启用实例的端口可达性
    # 与轮换/统计错开分钟，避免同一时刻集中占用 worker
    "probe-all-instances-every-30m": {
        "task": "apps.instances.tasks.probe_all_instances",
        "schedule": crontab(minute="*/30"),
        "kwargs": {"limit": 200},
        # 巡检结果有时效性，堆积的旧任务没有意义：超过 25 分钟即丢弃
        "options": {"expires": 60 * 25},
    },
}

app.conf.timezone = "Asia/Shanghai"
app.conf.task_track_started = True
app.conf.task_time_limit = 60 * 30
app.conf.task_soft_time_limit = 60 * 25


@app.task(bind=True, ignore_result=True)
def debug_task(self) -> None:
    """连通性自检任务，便于排查 broker 配置。"""
    print(f"Request: {self.request!r}")
