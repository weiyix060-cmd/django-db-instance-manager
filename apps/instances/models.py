"""领域模型：部门 / 集群 / 数据库实例 / 每日统计。

关系链：Department 1—N Cluster 1—N DBInstance
统计表：DailyInstanceStat 以 (stat_date, department, cluster) 为幂等键。

设计说明：
- 密码字段存密文（``password_encrypted``），字段名刻意不叫 password，
  避免有人误以为可以直接读出明文；明文只存在于服务层的内存变量中。
- 统计表冗余存 department 外键，而不只依赖 cluster 反查：
  1) 统计任务本身按部门聚合，冗余后可直接索引；
  2) 集群未来若迁移到其他部门，历史统计仍保留当时的归属，不会被追溯改写。
"""

from __future__ import annotations

from django.db import models


class TimeStampedModel(models.Model):
    """带创建/更新时间的抽象基类。"""

    created_at = models.DateTimeField("创建时间", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        abstract = True


class Department(TimeStampedModel):
    """部门。"""

    name = models.CharField("部门名称", max_length=64, unique=True)
    code = models.CharField("部门编码", max_length=32, unique=True)
    description = models.CharField("备注", max_length=255, blank=True, default="")

    class Meta:
        verbose_name = "部门"
        verbose_name_plural = "部门"
        ordering = ["code"]
        indexes = [models.Index(fields=["code"], name="idx_dept_code")]

    def __str__(self) -> str:
        return f"{self.name}({self.code})"


class Cluster(TimeStampedModel):
    """数据库集群，隶属于某个部门。"""

    class Engine(models.TextChoices):
        MYSQL = "mysql", "MySQL"
        POSTGRESQL = "postgresql", "PostgreSQL"
        REDIS = "redis", "Redis"
        MONGODB = "mongodb", "MongoDB"
        OTHER = "other", "其他"

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,  # 有集群引用时禁止删除部门，防止产生孤儿数据
        related_name="clusters",
        verbose_name="所属部门",
    )
    name = models.CharField("集群名称", max_length=64)
    code = models.CharField("集群编码", max_length=32)
    engine = models.CharField(
        "数据库类型", max_length=16, choices=Engine.choices, default=Engine.MYSQL
    )
    description = models.CharField("备注", max_length=255, blank=True, default="")

    class Meta:
        verbose_name = "集群"
        verbose_name_plural = "集群"
        ordering = ["department__code", "code"]
        constraints = [
            # 同一部门下集群编码唯一；不同部门可以重名
            models.UniqueConstraint(
                fields=["department", "code"], name="uniq_cluster_dept_code"
            ),
        ]
        indexes = [
            models.Index(fields=["department", "code"], name="idx_cluster_dept_code"),
        ]

    def __str__(self) -> str:
        return f"{self.department.code}/{self.code}"


class DBInstance(TimeStampedModel):
    """数据库实例，隶属于某个集群。"""

    class Status(models.TextChoices):
        UNKNOWN = "unknown", "未知"
        ONLINE = "online", "在线"
        OFFLINE = "offline", "离线"

    cluster = models.ForeignKey(
        Cluster,
        on_delete=models.CASCADE,  # 集群删除时其实例一并删除
        related_name="instances",
        verbose_name="所属集群",
    )
    name = models.CharField("实例名称", max_length=64)
    host = models.CharField("主机地址", max_length=128)
    port = models.PositiveIntegerField("端口", default=3306)
    username = models.CharField("连接账号", max_length=64)

    # 密文存储；明文不落库、不进日志
    password_encrypted = models.TextField("加密后的密码", blank=True, default="")
    # 便于轮换任务做增量筛选，避免全表扫描
    last_rotated_at = models.DateTimeField("密码最近轮换时间", null=True, blank=True)

    # 探测结果缓存，便于列表页直接展示状态而不必每次实时探测
    last_probe_at = models.DateTimeField("最近探测时间", null=True, blank=True)
    last_probe_ok = models.BooleanField("最近探测是否可达", null=True, blank=True)
    last_probe_latency_ms = models.FloatField("最近探测耗时(ms)", null=True, blank=True)

    status = models.CharField(
        "状态", max_length=16, choices=Status.choices, default=Status.UNKNOWN
    )
    is_active = models.BooleanField("是否启用", default=True)
    description = models.CharField("备注", max_length=255, blank=True, default="")

    class Meta:
        verbose_name = "数据库实例"
        verbose_name_plural = "数据库实例"
        ordering = ["cluster__department__code", "cluster__code", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["cluster", "name"], name="uniq_instance_cluster_name"
            ),
            models.UniqueConstraint(
                fields=["host", "port"], name="uniq_instance_host_port"
            ),
        ]
        indexes = [
            models.Index(fields=["cluster", "name"], name="idx_instance_cluster_name"),
            # 轮换任务的筛选条件：last_rotated_at 为空或早于阈值
            models.Index(fields=["last_rotated_at"], name="idx_instance_rotated_at"),
            models.Index(fields=["is_active"], name="idx_instance_active"),
        ]

    def __str__(self) -> str:
        return f"{self.name}@{self.host}:{self.port}"

    @property
    def department_id(self):
        """便捷访问所属部门，避免统计代码里写 cluster.department 触发额外查询。"""
        return self.cluster.department_id


class DailyInstanceStat(TimeStampedModel):
    """每日实例数量统计（按部门 × 集群维度）。"""

    stat_date = models.DateField("统计日期", db_index=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        related_name="daily_stats",
        verbose_name="部门",
    )
    cluster = models.ForeignKey(
        Cluster,
        on_delete=models.CASCADE,
        related_name="daily_stats",
        verbose_name="集群",
    )
    total_count = models.PositiveIntegerField("实例总数", default=0)
    active_count = models.PositiveIntegerField("启用实例数", default=0)

    class Meta:
        verbose_name = "每日实例统计"
        verbose_name_plural = "每日实例统计"
        ordering = ["-stat_date", "department__code", "cluster__code"]
        constraints = [
            # 幂等键：同一天同一部门同一集群只能有一条，保证任务重跑不产生重复行
            models.UniqueConstraint(
                fields=["stat_date", "department", "cluster"],
                name="uniq_daily_stat_date_dept_cluster",
            ),
        ]
        indexes = [
            models.Index(
                fields=["stat_date", "department"], name="idx_stat_date_dept"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.stat_date} {self.cluster} = {self.total_count}"
