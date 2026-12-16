"""视图层：只做 HTTP 语义转换，业务逻辑全部委托给 services。

约束：
- 不在视图里写 socket / 加解密 / 聚合计算
- 不在视图里直接操作 ORM 之外的外部资源
"""

from __future__ import annotations

import logging

from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.common.crypto import mask_secret
from apps.common.exceptions import ProbeError
from apps.instances.api.filters import ClusterFilter, DBInstanceFilter, StatFilter
from apps.instances.api.serializers import (
    ClusterSerializer,
    CredentialRevealSerializer,
    DailyInstanceStatSerializer,
    DBInstanceSerializer,
    DBInstanceWriteSerializer,
    DepartmentSerializer,
)
from apps.instances.models import Cluster, DailyInstanceStat, DBInstance, Department
from apps.instances.services.credential import CredentialService
from apps.instances.services.probe import ProbeService
from apps.instances.services.statistics import StatService

logger = logging.getLogger("apps.instances.api.views")


class DepartmentViewSet(viewsets.ModelViewSet):
    """部门 CRUD。"""

    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    search_fields = ["name", "code"]
    ordering_fields = ["code", "name", "created_at"]
    ordering = ["code"]

    def destroy(self, request, *args, **kwargs):
        """部门下仍有集群时拒绝删除，返回明确的业务提示而非数据库报错。"""
        instance = self.get_object()
        if instance.clusters.exists():
            return Response(
                {
                    "code": "department_in_use",
                    "message": f"部门 {instance.name} 下仍有集群，请先迁移或删除集群",
                },
                status=status.HTTP_409_CONFLICT,
            )
        return super().destroy(request, *args, **kwargs)


class ClusterViewSet(viewsets.ModelViewSet):
    """集群 CRUD。"""

    queryset = Cluster.objects.select_related("department").all()
    serializer_class = ClusterSerializer
    filterset_class = ClusterFilter
    search_fields = ["name", "code", "department__name"]
    ordering_fields = ["code", "name", "created_at"]
    ordering = ["department__code", "code"]


class DBInstanceViewSet(viewsets.ModelViewSet):
    """实例 CRUD + 探测 + 凭证管理。"""

    queryset = DBInstance.objects.select_related("cluster", "cluster__department").all()
    filterset_class = DBInstanceFilter
    search_fields = ["name", "host", "username", "cluster__name", "cluster__code"]
    ordering_fields = ["name", "host", "created_at", "last_probe_at", "last_rotated_at"]
    ordering = ["cluster__code", "name"]

    def get_serializer_class(self):
        """读用只读序列化器，写用带 password 的序列化器。"""
        if self.action in {"create", "update", "partial_update"}:
            return DBInstanceWriteSerializer
        return DBInstanceSerializer

    def create(self, request, *args, **kwargs):
        """创建后用读序列化器返回，确保响应里带 id 且不含任何密码字段。

        若直接返回写序列化器的 data，客户端拿不到新资源主键，
        还得再查一次列表，属于接口设计缺陷。
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(
            DBInstanceSerializer(instance).data, status=status.HTTP_201_CREATED
        )

    def update(self, request, *args, **kwargs):
        """更新后同样用读序列化器返回。"""
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(DBInstanceSerializer(instance).data)

    # -- 主动探测 ----------------------------------------------------------
    @action(detail=True, methods=["post"], url_path="probe")
    def probe(self, request, pk=None):
        """探测该实例的 TCP 端口是否可达。

        同步执行，超时由 ``settings.PROBE_TIMEOUT`` 控制（默认 2.5s）。
        结果会回写到实例的 last_probe_* 字段，列表页可直接展示。
        """
        instance = self.get_object()
        service = ProbeService()
        try:
            result = service.probe_instance(instance)
        except ProbeError as exc:
            return Response(
                {"code": exc.code, "message": exc.message, "detail": exc.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(result.as_dict(), status=status.HTTP_200_OK)

    # -- 凭证 --------------------------------------------------------------
    @action(detail=True, methods=["post"], url_path="rotate-credential")
    def rotate_credential(self, request, pk=None):
        """手动轮换该实例密码。

        响应中只返回脱敏后的新密码，完整明文需调用 reveal 接口获取，
        避免明文出现在可能被记录的响应体/日志里。
        """
        instance = self.get_object()
        service = CredentialService()
        new_password = service.rotate_one(instance)
        return Response(
            {
                "id": instance.pk,
                "name": instance.name,
                "rotated_at": instance.last_rotated_at,
                "password_masked": mask_secret(new_password),
                "message": "密码已轮换，如需完整明文请调用 reveal 接口",
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="reveal-credential")
    def reveal_credential(self, request, pk=None):
        """查看当前明文凭证。

        生产环境应在此处加二次鉴权与审计日志（谁、何时、查看了哪个实例）。
        """
        instance = self.get_object()
        service = CredentialService()
        plaintext = service.get_password(instance)
        logger.warning(
            "凭证被查看 instance_id=%s name=%s", instance.pk, instance.name
        )
        payload = {
            "id": instance.pk,
            "name": instance.name,
            "username": instance.username,
            "password": plaintext,
            "last_rotated_at": instance.last_rotated_at,
        }
        return Response(CredentialRevealSerializer(payload).data)

    # -- 批量探测（附加能力） ----------------------------------------------
    @action(detail=False, methods=["post"], url_path="probe-batch")
    def probe_batch(self, request):
        """按集群批量探测，便于一次刷新整个集群的在线状态。"""
        cluster_id = request.data.get("cluster_id")
        qs = self.get_queryset().filter(is_active=True)
        if cluster_id:
            qs = qs.filter(cluster_id=cluster_id)

        service = ProbeService()
        results = []
        for instance in qs[:100]:  # 单次最多 100 个，防止请求被长时间占用
            try:
                results.append(service.probe_instance(instance).as_dict())
            except ProbeError as exc:
                results.append({"id": instance.pk, "error": exc.message})
        return Response({"count": len(results), "results": results})


class DailyStatViewSet(viewsets.ReadOnlyModelViewSet):
    """每日统计只读接口。"""

    queryset = DailyInstanceStat.objects.select_related("department", "cluster").all()
    serializer_class = DailyInstanceStatSerializer
    filterset_class = StatFilter
    ordering_fields = ["stat_date", "total_count"]
    ordering = ["-stat_date"]

    @action(detail=False, methods=["post"], url_path="rebuild")
    def rebuild(self, request):
        """手动触发某日统计重建（幂等，可安全重跑）。"""
        raw_date = request.data.get("stat_date")
        target_date = None
        if raw_date:
            try:
                target_date = timezone.datetime.strptime(raw_date, "%Y-%m-%d").date()
            except (TypeError, ValueError):
                return Response(
                    {"code": "invalid_date", "message": "stat_date 格式应为 YYYY-MM-DD"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        summary = StatService().build_daily_stats(target_date)
        return Response(summary.as_dict(), status=status.HTTP_200_OK)
