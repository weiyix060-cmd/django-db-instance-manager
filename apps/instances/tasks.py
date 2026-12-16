"""Celery 任务层。

设计原则：任务函数只做「取参数 → 调服务 → 记日志 → 返回摘要」，
不承载业务逻辑。这样同一份逻辑既被 Beat 周期调用，
也能被 HTTP 接口或管理命令手动触发，且单元测试可以绕过 Celery 直接测服务。

任务命名与 ``config/celery.py`` 中的 ``beat_schedule`` 必须保持一致，
否则 Beat 会因找不到任务而静默失败（只打 warning）。
"""

from __future__ import annotations

import logging

from celery import shared_task

from apps.instances.services.credential import CredentialService
from apps.instances.services.statistics import StatService

logger = logging.getLogger("apps.instances.tasks")


@shared_task(
    name="apps.instances.tasks.rotate_instance_credentials",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
)
def rotate_instance_credentials(
    self, batch_size: int = 500, dry_run: bool = False, instance_id: int | None = None
) -> dict:
    """每 12 小时轮换到期实例的密码。

    参数：
        batch_size: 单批处理条数，避免一次加载过多记录
        dry_run: 只统计不写库，用于上线前验证筛选条件是否正确
        instance_id: 指定单个实例时只轮换该条，供手动补做

    异常处理：
        轮换是「幂等可重试」操作（下次运行会重新筛选到期记录），
        因此整批失败时重试是安全的；单条失败已在服务层捕获，不会中断整批。
    """
    logger.info(
        "开始密码轮换任务 batch_size=%s dry_run=%s instance_id=%s",
        batch_size,
        dry_run,
        instance_id,
    )
    try:
        service = CredentialService()
        if instance_id:
            service.rotate_by_id(instance_id)
            return {"mode": "single", "instance_id": instance_id, "rotated": 1}
        summary = service.rotate_due_credentials(batch_size=batch_size, dry_run=dry_run)
        return summary.as_dict()
    except Exception as exc:  # noqa: BLE001
        logger.exception("密码轮换任务失败")
        # 指数退避重试，最多 3 次；仍失败则记录并抛出，交由监控告警
        raise self.retry(exc=exc, countdown=60 * (2**self.request.retries))


@shared_task(
    name="apps.instances.tasks.build_daily_instance_stats",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
)
def build_daily_instance_stats(
    self, stat_date: str | None = None
) -> dict:
    """每天 00:00 生成前一天的实例数量统计。

    参数：
        stat_date: 指定统计日期（YYYY-MM-DD），为空时统计昨天

    幂等性：
        依赖 ``update_or_create`` + 唯一约束，重跑不会产生重复行，
        因此重试与手动补数据都是安全的。

    注意：
        本任务使用 ``bind=True``，第一个参数必须是 ``self``（Task 实例）。
        若漏写 ``self``，Celery 会把 Task 对象当作 ``stat_date`` 传入，
        导致 ``date.fromisoformat`` 收到非字符串而报错——这类错误在
        eager 模式下能立即暴露，但在真实 worker 里只表现为任务失败。
    """
    from datetime import date

    target = None
    if stat_date:
        try:
            target = date.fromisoformat(str(stat_date))
        except (TypeError, ValueError):
            logger.error("stat_date 格式非法：%s，回退为统计昨天", stat_date)
            target = None

    logger.info("开始每日统计任务 stat_date=%s", target or "昨天")
    try:
        summary = StatService().build_daily_stats(target)
        return summary.as_dict()
    except Exception as exc:  # noqa: BLE001
        logger.exception("每日统计任务失败")
        raise self.retry(exc=exc, countdown=120 * (2**self.request.retries))


@shared_task(name="apps.instances.tasks.probe_all_instances")
def probe_all_instances(limit: int = 500) -> dict:
    """批量探测所有启用实例（附加能力，可挂到 Beat 做周期性巡检）。

    当前未加入 ``beat_schedule``：题目只要求「按需探测」，
    周期巡检属于额外能力，保留入口但默认不启用，避免笔试演示时误产生大量网络请求。
    """
    from apps.instances.models import DBInstance
    from apps.instances.services.probe import ProbeService

    service = ProbeService()
    reachable = 0
    failed = 0
    for instance in DBInstance.objects.filter(is_active=True)[:limit]:
        result = service.probe_instance(instance)
        if result.reachable:
            reachable += 1
        else:
            failed += 1
    summary = {"total": reachable + failed, "reachable": reachable, "failed": failed}
    logger.info("批量探测完成：%s", summary)
    return summary
