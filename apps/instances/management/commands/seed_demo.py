"""生成演示数据：3 个部门、6 个集群、20 个实例。

用法::

    python manage.py seed_demo          # 幂等，已存在则跳过
    python manage.py seed_demo --reset  # 先清空业务数据再生成

清空只作用于本项目的 4 张业务表，不会触碰 auth/admin 等系统表。
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.instances.models import Cluster, DailyInstanceStat, DBInstance, Department
from apps.instances.services.credential import CredentialService

DEPARTMENTS = [
    ("基础架构部", "INFRA"),
    ("数据平台部", "DATA"),
    ("业务研发部", "BIZ"),
]

CLUSTERS = [
    ("INFRA", "core-trade", "核心交易库", "mysql"),
    ("INFRA", "gateway", "网关配置库", "redis"),
    ("DATA", "dw", "数据仓库", "postgresql"),
    ("DATA", "olap", "分析型集群", "postgresql"),
    ("BIZ", "order", "订单库", "mysql"),
    ("BIZ", "user", "用户库", "mysql"),
]

INSTANCES = [
    ("core-trade", "trade-master-01", "10.10.1.11", 3306),
    ("core-trade", "trade-master-02", "10.10.1.12", 3306),
    ("core-trade", "trade-slave-01", "10.10.1.13", 3306),
    ("core-trade", "trade-slave-02", "10.10.1.14", 3306),
    ("gateway", "gw-cache-01", "10.10.2.11", 6379),
    ("gateway", "gw-cache-02", "10.10.2.12", 6379),
    ("dw", "dw-primary-01", "10.20.1.11", 5432),
    ("dw", "dw-replica-01", "10.20.1.12", 5432),
    ("dw", "dw-replica-02", "10.20.1.13", 5432),
    ("dw", "dw-replica-03", "10.20.1.14", 5432),
    ("olap", "olap-node-01", "10.20.2.11", 5432),
    ("olap", "olap-node-02", "10.20.2.12", 5432),
    ("olap", "olap-node-03", "10.20.2.13", 5432),
    ("order", "order-master-01", "10.30.1.11", 3306),
    ("order", "order-master-02", "10.30.1.12", 3306),
    ("order", "order-slave-01", "10.30.1.13", 3306),
    ("order", "order-slave-02", "10.30.1.14", 3306),
    ("user", "user-master-01", "10.30.2.11", 3306),
    ("user", "user-slave-01", "10.30.2.12", 3306),
    ("user", "user-slave-02", "10.30.2.13", 3306),
]


class Command(BaseCommand):
    help = "生成演示数据（3 部门 / 6 集群 / 20 实例）"

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset", action="store_true", help="先清空本项目业务数据"
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options["reset"]:
            # 只清本项目 4 张表；顺序遵循外键依赖（先子后父）
            DailyInstanceStat.objects.all().delete()
            DBInstance.objects.all().delete()
            Cluster.objects.all().delete()
            Department.objects.all().delete()
            self.stdout.write(self.style.WARNING("已清空业务数据"))

        dept_map = {}
        for name, code in DEPARTMENTS:
            dept, _ = Department.objects.get_or_create(
                code=code, defaults={"name": name}
            )
            dept_map[code] = dept

        cluster_map = {}
        for dept_code, code, name, engine in CLUSTERS:
            cluster, _ = Cluster.objects.get_or_create(
                department=dept_map[dept_code],
                code=code,
                defaults={"name": name, "engine": engine},
            )
            cluster_map[code] = cluster

        created = 0
        for cluster_code, name, host, port in INSTANCES:
            exists = DBInstance.objects.filter(host=host, port=port).exists()
            if exists:
                continue
            instance = DBInstance(
                cluster=cluster_map[cluster_code],
                name=name,
                host=host,
                port=port,
                username="app_user",
            )
            CredentialService.set_password(instance, CredentialService.generate_password())
            instance.save()
            created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"演示数据就绪：部门 {Department.objects.count()} 个，"
                f"集群 {Cluster.objects.count()} 个，"
                f"实例 {DBInstance.objects.count()} 个（本次新增 {created} 个）"
            )
        )
