"""序列化器。

关键点：
1. ``password`` 只写不读（write_only），列表/详情接口永不返回明文或密文。
2. ``password_encrypted`` 不出现在任何输出序列化器中，
   即使有人误写 ``fields = "__all__"`` 也不会泄露密文。
3. 写入时把明文密码交给 CredentialService 加密，序列化器不碰加密细节。
"""

from __future__ import annotations

from rest_framework import serializers

from apps.instances.models import Cluster, DailyInstanceStat, DBInstance, Department
from apps.instances.services.credential import CredentialService


class DepartmentSerializer(serializers.ModelSerializer):
    cluster_count = serializers.IntegerField(source="clusters.count", read_only=True)

    class Meta:
        model = Department
        fields = [
            "id",
            "name",
            "code",
            "description",
            "cluster_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class ClusterSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    instance_count = serializers.IntegerField(source="instances.count", read_only=True)

    class Meta:
        model = Cluster
        fields = [
            "id",
            "department",
            "department_name",
            "name",
            "code",
            "engine",
            "description",
            "instance_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        # 关闭 DRF 自动生成的 UniqueTogetherValidator，
        # 由下面的 validate() 给出字段级、可读性更好的错误信息
        validators = []

    def validate(self, attrs):
        """同一部门下集群编码唯一，提前给出友好错误而不是等数据库报 IntegrityError。"""
        department = attrs.get("department") or getattr(self.instance, "department", None)
        code = attrs.get("code") or getattr(self.instance, "code", None)
        if department and code:
            qs = Cluster.objects.filter(department=department, code=code)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"code": f"部门 {department.code} 下已存在编码为 {code} 的集群"}
                )
        return attrs


class DBInstanceSerializer(serializers.ModelSerializer):
    """实例读序列化器：不包含任何密码字段。"""

    cluster_name = serializers.CharField(source="cluster.name", read_only=True)
    department_id = serializers.IntegerField(read_only=True)
    department_name = serializers.CharField(
        source="cluster.department.name", read_only=True
    )

    class Meta:
        model = DBInstance
        fields = [
            "id",
            "cluster",
            "cluster_name",
            "department_id",
            "department_name",
            "name",
            "host",
            "port",
            "username",
            "status",
            "is_active",
            "description",
            "last_rotated_at",
            "last_probe_at",
            "last_probe_ok",
            "last_probe_latency_ms",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "last_rotated_at",
            "last_probe_at",
            "last_probe_ok",
            "last_probe_latency_ms",
            "created_at",
            "updated_at",
        ]


class DBInstanceWriteSerializer(serializers.ModelSerializer):
    """实例写序列化器：password 只写不读，落库前加密。"""

    password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        min_length=8,
        max_length=128,
        help_text="实例密码明文，仅用于写入，服务端加密后落库，任何接口都不会返回。",
    )

    class Meta:
        model = DBInstance
        fields = [
            "cluster",
            "name",
            "host",
            "port",
            "username",
            "password",
            "is_active",
            "description",
        ]
        # 关闭自动 UniqueTogetherValidator，改由 validate() 给出字段级错误
        validators = []

    def validate(self, attrs):
        """校验同一集群下实例名唯一、host:port 全局唯一。"""
        cluster = attrs.get("cluster") or getattr(self.instance, "cluster", None)
        name = attrs.get("name") or getattr(self.instance, "name", None)
        host = attrs.get("host") or getattr(self.instance, "host", None)
        port = attrs.get("port") or getattr(self.instance, "port", None)

        if cluster and name:
            qs = DBInstance.objects.filter(cluster=cluster, name=name)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"name": f"集群 {cluster.code} 下已存在名为 {name} 的实例"}
                )

        if host and port:
            qs = DBInstance.objects.filter(host=host, port=port)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"host": f"{host}:{port} 已被其他实例占用"}
                )
        return attrs

    def create(self, validated_data):
        plaintext = validated_data.pop("password", "") or CredentialService.generate_password()
        instance = DBInstance(**validated_data)
        # 加密交给服务层，序列化器不感知加密实现
        CredentialService.set_password(instance, plaintext)
        instance.save()
        return instance

    def update(self, instance, validated_data):
        plaintext = validated_data.pop("password", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if plaintext:
            CredentialService.set_password(instance, plaintext)
        instance.save()
        return instance


class ProbeResultSerializer(serializers.Serializer):
    """探测接口的响应结构（仅用于文档展示，不参与校验）。"""

    reachable = serializers.BooleanField()
    host = serializers.CharField()
    port = serializers.IntegerField()
    latency_ms = serializers.FloatField()
    error_code = serializers.CharField(allow_null=True)
    error_message = serializers.CharField(allow_null=True)
    checked_at = serializers.CharField()


class CredentialRevealSerializer(serializers.Serializer):
    """查看凭证的响应结构。"""

    id = serializers.IntegerField()
    name = serializers.CharField()
    username = serializers.CharField()
    password = serializers.CharField()
    last_rotated_at = serializers.DateTimeField(allow_null=True)


class DailyInstanceStatSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)
    cluster_name = serializers.CharField(source="cluster.name", read_only=True)
    cluster_code = serializers.CharField(source="cluster.code", read_only=True)

    class Meta:
        model = DailyInstanceStat
        fields = [
            "id",
            "stat_date",
            "department",
            "department_name",
            "department_code",
            "cluster",
            "cluster_name",
            "cluster_code",
            "total_count",
            "active_count",
            "created_at",
        ]
        read_only_fields = fields
