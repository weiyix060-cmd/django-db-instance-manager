"""手动生成每日统计。

用途：
    - 演示时不必等到 00:00
    - 补数据：--start 与 --end 生成区间
"""

from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.instances.services.statistics import StatService


class Command(BaseCommand):
    help = "生成指定日期的实例数量统计（默认昨天），幂等可重跑"

    def add_arguments(self, parser):
        parser.add_argument("--date", type=str, default=None, help="统计日期 YYYY-MM-DD")
        parser.add_argument("--start", type=str, default=None, help="区间起始日期")
        parser.add_argument("--end", type=str, default=None, help="区间结束日期")
        parser.add_argument("--dry-run", action="store_true", help="不写库")

    def handle(self, *args, **options):
        service = StatService()

        if options["start"] and options["end"]:
            try:
                start = date.fromisoformat(options["start"])
                end = date.fromisoformat(options["end"])
            except ValueError as exc:
                raise CommandError(f"日期格式错误，应为 YYYY-MM-DD：{exc}") from exc
            if start > end:
                raise CommandError("--start 不能晚于 --end")
            results = service.build_stats_range(start, end)
            self.stdout.write(self.style.SUCCESS(f"已生成 {len(results)} 天统计"))
            return

        target = None
        if options["date"]:
            try:
                target = date.fromisoformat(options["date"])
            except ValueError as exc:
                raise CommandError(f"日期格式错误，应为 YYYY-MM-DD：{exc}") from exc

        summary = service.build_daily_stats(target, dry_run=options["dry_run"])
        prefix = "[dry-run] " if options["dry_run"] else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}{summary.stat_date}：共 {summary.groups} 组，"
                f"新建 {summary.created} 条，更新 {summary.updated} 条"
            )
        )
