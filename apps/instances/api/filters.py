"""查询过滤器：把常用筛选条件声明化，避免视图里堆 if。"""

from __future__ import annotations

import django_filters

from apps.instances.models import Cluster, DailyInstanceStat, DBInstance


class ClusterFilter(django_filters.FilterSet):
    department = django_filters.NumberFilter(field_name="department_id")
    department_code = django_filters.CharFilter(field_name="department__code")
    engine = django_filters.CharFilter(field_name="engine")
    name_contains = django_filters.CharFilter(field_name="name", lookup_expr="icontains")

    class Meta:
        model = Cluster
        fields = ["department", "department_code", "engine"]


class DBInstanceFilter(django_filters.FilterSet):
    cluster = django_filters.NumberFilter(field_name="cluster_id")
    cluster_code = django_filters.CharFilter(field_name="cluster__code")
    department = django_filters.NumberFilter(field_name="cluster__department_id")
    department_code = django_filters.CharFilter(field_name="cluster__department__code")
    status = django_filters.CharFilter(field_name="status")
    is_active = django_filters.BooleanFilter(field_name="is_active")
    # 便于运维快速筛出「不可达」或「从未探测」的实例
    probe_ok = django_filters.BooleanFilter(field_name="last_probe_ok")
    never_probed = django_filters.BooleanFilter(
        field_name="last_probe_at", lookup_expr="isnull"
    )
    host_contains = django_filters.CharFilter(field_name="host", lookup_expr="icontains")

    class Meta:
        model = DBInstance
        fields = ["cluster", "department", "status", "is_active"]


class StatFilter(django_filters.FilterSet):
    stat_date = django_filters.DateFilter(field_name="stat_date")
    stat_date_gte = django_filters.DateFilter(field_name="stat_date", lookup_expr="gte")
    stat_date_lte = django_filters.DateFilter(field_name="stat_date", lookup_expr="lte")
    department = django_filters.NumberFilter(field_name="department_id")
    department_code = django_filters.CharFilter(field_name="department__code")
    cluster = django_filters.NumberFilter(field_name="cluster_id")

    class Meta:
        model = DailyInstanceStat
        fields = ["stat_date", "department", "cluster"]
