"""统计服务测试：聚合正确性、幂等、空集群补零。"""

from __future__ import annotations

from datetime import date, timedelta

from apps.instances.models import DailyInstanceStat
from apps.instances.services.statistics import StatService
from apps.instances.tests.base import BaseDataTestCase


class CollectCountsTests(BaseDataTestCase):
    def test_counts_grouped_by_cluster(self):
        self.create_instance(cluster=self.cluster_a1, name="a1-1", port=3306)
        self.create_instance(cluster=self.cluster_a1, name="a1-2", port=3307)
        self.create_instance(cluster=self.cluster_a2, name="a2-1", port=3308)

        counts = StatService().collect_counts()
        by_cluster = {item["cluster_id"]: item for item in counts}

        self.assertEqual(by_cluster[self.cluster_a1.id]["total"], 2)
        self.assertEqual(by_cluster[self.cluster_a2.id]["total"], 1)

    def test_empty_cluster_is_zero_not_missing(self):
        """没有任何实例的集群也应出现在统计里，否则报表会缺行。"""
        counts = StatService().collect_counts()
        by_cluster = {item["cluster_id"]: item for item in counts}
        self.assertIn(self.cluster_empty.id, by_cluster)
        self.assertEqual(by_cluster[self.cluster_empty.id]["total"], 0)

    def test_active_count_excludes_inactive(self):
        self.create_instance(cluster=self.cluster_a1, name="on", port=3306)
        self.create_instance(
            cluster=self.cluster_a1, name="off", port=3307, is_active=False
        )
        counts = StatService().collect_counts()
        row = next(c for c in counts if c["cluster_id"] == self.cluster_a1.id)
        self.assertEqual(row["total"], 2)
        self.assertEqual(row["active"], 1)


class BuildDailyStatsTests(BaseDataTestCase):
    def test_writes_rows(self):
        self.create_instance(cluster=self.cluster_a1, name="i1", port=3306)
        target = date(2026, 12, 15)
        summary = StatService().build_daily_stats(target)

        self.assertEqual(summary.created, 4)  # 4 个集群
        self.assertEqual(DailyInstanceStat.objects.filter(stat_date=target).count(), 4)

    def test_idempotent_rerun(self):
        """重复执行不应产生重复行，只更新已有行。"""
        self.create_instance(cluster=self.cluster_a1, name="i1", port=3306)
        target = date(2026, 12, 15)
        service = StatService()

        first = service.build_daily_stats(target)
        second = service.build_daily_stats(target)

        self.assertEqual(first.created, 4)
        self.assertEqual(second.created, 0)
        self.assertEqual(second.updated, 4)
        self.assertEqual(DailyInstanceStat.objects.filter(stat_date=target).count(), 4)

    def test_rerun_reflects_data_change(self):
        """重跑应反映最新的实例数量，而不是停留在首次快照。"""
        self.create_instance(cluster=self.cluster_a1, name="i1", port=3306)
        target = date(2026, 12, 15)
        service = StatService()
        service.build_daily_stats(target)

        self.create_instance(cluster=self.cluster_a1, name="i2", port=3307)
        service.build_daily_stats(target)

        row = DailyInstanceStat.objects.get(
            stat_date=target, cluster=self.cluster_a1
        )
        self.assertEqual(row.total_count, 2)

    def test_default_date_is_yesterday(self):
        """默认统计昨天：00:00 触发时统计今天等于统计空壳。"""
        summary = StatService().build_daily_stats()
        expected = (date.today() - timedelta(days=1)).isoformat()
        self.assertEqual(summary.stat_date, expected)

    def test_dry_run_writes_nothing(self):
        summary = StatService().build_daily_stats(date(2026, 12, 15), dry_run=True)
        self.assertEqual(summary.groups, 4)
        self.assertEqual(summary.written, 0)
        self.assertEqual(DailyInstanceStat.objects.count(), 0)

    def test_build_stats_range(self):
        results = StatService().build_stats_range(
            date(2026, 12, 1), date(2026, 12, 3)
        )
        self.assertEqual(len(results), 3)
        self.assertEqual(DailyInstanceStat.objects.count(), 12)
