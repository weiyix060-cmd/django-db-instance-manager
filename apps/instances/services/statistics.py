"""每日统计：按部门 × 集群维度汇总实例数量并入库。

为什么用聚合 SQL 而不是 Python 循环：
    一次 ``values().annotate(Count())`` 只发一条 SQL；
    循环统计会产生 N+1 查询，实例规模上千时差异明显。

为什么用 ``update_or_create`` 而不是 ``create``：
    任务重跑（手动补数据、Beat 抖动、部署后重试）必须幂等。
    依赖模型上的 ``uniq_daily_stat_date_dept_cluster`` 唯一约束兜底，
    即使并发执行也不会产生重复行。

为什么统计表要冗余 department 外键：
    1) 统计任务本身按部门聚合，冗余后可直接索引查询；
    2) 集群未来若迁移到其他部门，历史统计仍保留当时的归属，不会被追溯改写。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.instances.models import Cluster, DailyInstanceStat

logger = logging.getLogger("apps.instances.services.statistics")


@dataclass
class StatSummary:
    """统计任务结果汇总。"""

    stat_date: str
    groups: int = 0
    written: int = 0
    created: int = 0
    updated: int = 0

    def as_dict(self) -> dict:
        return {
            "stat_date": self.stat_date,
            "groups": self.groups,
            "written": self.written,
            "created": self.created,
            "updated": self.updated,
        }


class StatService:
    """每日实例数量统计。"""

    def collect_counts(self) -> list[dict]:
        """按 (部门, 集群) 聚合实例数量。

        返回结构::

            [{"department_id": 1, "cluster_id": 2, "total": 5, "active": 4}, ...]

        说明：以 ``Cluster`` 为主表做左连接，这样「没有任何实例的集群」
        也会产出一条 total=0 的记录，统计口径更完整——否则报表会缺行，
        看起来像数据丢失。
        """
        rows = (
            Cluster.objects.values("department_id", "id")
            .annotate(
                total=Count("instances", distinct=True),
                active=Count(
                    "instances",
                    filter=Q(instances__is_active=True),
                    distinct=True,
                ),
            )
            .order_by("department_id", "id")
        )
        return [
            {
                "department_id": row["department_id"],
                "cluster_id": row["id"],
                "total": row["total"],
                "active": row["active"],
            }
            for row in rows
        ]

    def build_daily_stats(
        self, stat_date: date | None = None, *, dry_run: bool = False
    ) -> StatSummary:
        """生成指定日期的统计数据并入库。

        默认统计「昨天」：任务在 00:00 触发，此时「今天」刚开始，
        统计今天等于统计一个空壳；统计昨天才是完整的一天。
        """
        target_date = stat_date or (timezone.localdate() - timezone.timedelta(days=1))
        counts = self.collect_counts()
        summary = StatSummary(stat_date=target_date.isoformat(), groups=len(counts))

        if dry_run:
            logger.info("dry-run：%s 共 %s 组，不写库", target_date, len(counts))
            return summary

        with transaction.atomic():
            for item in counts:
                _, created = DailyInstanceStat.objects.update_or_create(
                    stat_date=target_date,
                    department_id=item["department_id"],
                    cluster_id=item["cluster_id"],
                    defaults={
                        "total_count": item["total"],
                        "active_count": item["active"],
                    },
                )
                summary.written += 1
                if created:
                    summary.created += 1
                else:
                    summary.updated += 1

        logger.info("每日统计完成：%s", summary.as_dict())
        return summary

    def build_stats_range(self, start: date, end: date) -> list[dict]:
        """补数据：生成一个日期区间的统计（含首尾）。"""
        results = []
        current = start
        while current <= end:
            results.append(self.build_daily_stats(current).as_dict())
            current += timezone.timedelta(days=1)
        return results

    def latest_stats(self, limit_days: int = 7) -> list[DailyInstanceStat]:
        """查询最近若干天的统计，供只读接口使用。"""
        cutoff = timezone.localdate() - timezone.timedelta(days=limit_days)
        return list(
            DailyInstanceStat.objects.filter(stat_date__gte=cutoff)
            .select_related("department", "cluster")
            .order_by("-stat_date", "department__code", "cluster__code")
        )
