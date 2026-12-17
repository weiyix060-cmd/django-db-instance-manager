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


@shared_task(
    name="apps.instances.tasks.probe_all_instances",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
)
def probe_all_instances(
    self,
    limit: int = 200,
    timeout: float | None = None,
    only_unprobed: bool = False,
    max_workers: int = 16,
) -> dict:
    """周期巡检：并发探测所有启用实例的 TCP 端口可达性。

    参数：
        limit: 单次最多探测多少个实例，防止实例规模变大后任务长时间占用 worker
        timeout: 单次探测超时（秒），默认取 settings.PROBE_TIMEOUT
        only_unprobed: 只探测从未探测过的实例，用于首次批量初始化
        max_workers: 并发线程数。单个不可达地址要等满超时，
                     串行 20 个实测 50.7s，并发后降到约 3s

    设计说明：
        1. 结果逐条回写（last_probe_* 与 status），不做批量 UPDATE：
           每个实例的探测结果不同，且需要精确的 updated_at，
           逐条 save(update_fields=...) 更直观且能触发 auto_now。
        2. 单条探测失败不中断整批：一个实例的 socket 异常不应让整轮巡检报废。
           异常与「不可达」分开统计（errors vs failed），排障方向不同。
        3. 整体异常才重试：网络层问题（如 DNS 服务不可用）可能恢复，值得重试。
        4. 并发用线程池而非 asyncio：socket 是阻塞 IO，线程池改造成本最低。
    """
    from apps.instances.models import DBInstance
    from apps.instances.services.probe import ProbeService

    service = ProbeService(timeout=timeout)

    queryset = DBInstance.objects.filter(is_active=True).select_related("cluster")
    if only_unprobed:
        queryset = queryset.filter(last_probe_at__isnull=True)
    # 用 order_by + 切片保证 limit 生效且结果稳定；不加 order_by 时
    # SQLite 的切片顺序不保证，重复执行可能反复探测同一批
    instances = list(queryset.order_by("id")[:limit])

    reachable = 0
    failed = 0
    errors = 0

    try:
        # 第一阶段：并发做网络探测，不碰数据库
        outcomes = service.probe_many(instances, max_workers=max_workers)

        # 第二阶段：串行回写。SQLite 多线程并发写会抛 "database table is locked"，
        # 因此回写必须单线程完成；写库很快，不构成瓶颈
        for instance, result, exc in outcomes:
            if exc is not None:
                errors += 1
                logger.error(
                    "探测实例 %s(%s) 时发生异常：%s",
                    instance.name,
                    instance.pk,
                    exc,
                    exc_info=exc,
                )
                continue
            try:
                service.apply_result(instance, result)
            except Exception as exc:  # noqa: BLE001 单条回写失败不中断整批
                errors += 1
                logger.error(
                    "回写实例 %s(%s) 探测结果失败：%s",
                    instance.name,
                    instance.pk,
                    exc,
                    exc_info=exc,
                )
                continue
            if result.reachable:
                reachable += 1
            else:
                failed += 1
    except Exception as exc:  # noqa: BLE001
        logger.exception("批量探测任务整体失败")
        raise self.retry(exc=exc, countdown=60 * (2**self.request.retries))

    summary = {
        "total": len(instances),
        "reachable": reachable,
        "failed": failed,
        "errors": errors,
        "only_unprobed": only_unprobed,
        "max_workers": max_workers,
    }
    logger.info("批量探测完成：%s", summary)
    return summary
