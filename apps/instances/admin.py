"""Django Admin 配置，便于演示时维护数据。"""

from django.contrib import admin

from apps.instances.models import Cluster, DailyInstanceStat, DBInstance, Department


class ClusterInline(admin.TabularInline):
    model = Cluster
    extra = 0
    fields = ["name", "code", "engine", "description"]


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "cluster_count", "created_at"]
    search_fields = ["code", "name"]
    inlines = [ClusterInline]

    @admin.display(description="集群数")
    def cluster_count(self, obj) -> int:
        return obj.clusters.count()


class DBInstanceInline(admin.TabularInline):
    model = DBInstance
    extra = 0
    fields = ["name", "host", "port", "username", "status", "is_active"]
    readonly_fields = ["status"]


@admin.register(Cluster)
class ClusterAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "department", "engine", "instance_count"]
    list_filter = ["engine", "department"]
    search_fields = ["code", "name", "department__name"]
    inlines = [DBInstanceInline]

    @admin.display(description="实例数")
    def instance_count(self, obj) -> int:
        return obj.instances.count()


@admin.register(DBInstance)
class DBInstanceAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "host",
        "port",
        "cluster",
        "status",
        "is_active",
        "last_probe_ok",
        "last_rotated_at",
    ]
    list_filter = ["status", "is_active", "cluster__department", "cluster__engine"]
    search_fields = ["name", "host", "username"]
    readonly_fields = [
        "password_encrypted",
        "last_rotated_at",
        "last_probe_at",
        "last_probe_ok",
        "last_probe_latency_ms",
        "created_at",
        "updated_at",
    ]
    # 刻意排除 password_encrypted，避免密文在后台被直接复制
    exclude = ["password_encrypted"]


@admin.register(DailyInstanceStat)
class DailyInstanceStatAdmin(admin.ModelAdmin):
    list_display = ["stat_date", "department", "cluster", "total_count", "active_count"]
    list_filter = ["stat_date", "department"]
    search_fields = ["department__name", "cluster__name"]
    date_hierarchy = "stat_date"
