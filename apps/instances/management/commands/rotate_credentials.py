"""手动触发密码轮换。

用途：
    - 本地演示：不必启动 Beat，直接跑一条命令就能看到轮换效果
    - 线上补做：Beat 漏跑后手动补齐
    - 排障：用 --dry-run 先确认会命中哪些记录

与 Celery 任务共用 ``CredentialService``，不重复实现逻辑。
"""

from django.core.management.base import BaseCommand, CommandError

from apps.instances.models import DBInstance
from apps.instances.services.credential import CredentialService


class Command(BaseCommand):
    help = "轮换已到期的数据库实例密码（默认 12 小时未轮换的实例）"

    def add_arguments(self, parser):
        parser.add_argument(
            "--batch-size", type=int, default=500, help="单批处理条数，默认 500"
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="只统计命中数量，不写库"
        )
        parser.add_argument(
            "--instance-id", type=int, default=None, help="只轮换指定实例"
        )
        parser.add_argument(
            "--rotate-hours", type=int, default=None, help="覆盖轮换周期（小时）"
        )

    def handle(self, *args, **options):
        service = CredentialService(rotate_hours=options.get("rotate_hours"))

        instance_id = options.get("instance_id")
        if instance_id:
            if not DBInstance.objects.filter(pk=instance_id).exists():
                raise CommandError(f"实例 {instance_id} 不存在")
            new_password = service.rotate_by_id(instance_id)
            from apps.common.crypto import mask_secret

            self.stdout.write(
                self.style.SUCCESS(
                    f"实例 {instance_id} 密码已轮换：{mask_secret(new_password)}"
                )
            )
            return

        summary = service.rotate_due_credentials(
            batch_size=options["batch_size"], dry_run=options["dry_run"]
        )
        prefix = "[dry-run] " if options["dry_run"] else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}扫描 {summary.scanned} 条，轮换 {summary.rotated} 条，"
                f"跳过 {summary.skipped} 条，失败 {summary.failed} 条"
            )
        )
