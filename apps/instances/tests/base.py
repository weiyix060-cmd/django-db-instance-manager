"""测试公共夹具：构造部门/集群/实例的最小数据集。"""

from __future__ import annotations

from django.test import TestCase

from apps.instances.models import Cluster, DBInstance, Department
from apps.instances.services.credential import CredentialService


class BaseDataTestCase(TestCase):
    """提供一组可直接使用的测试数据。"""

    @classmethod
    def setUpTestData(cls):
        cls.dept_a = Department.objects.create(name="基础架构部", code="INFRA")
        cls.dept_b = Department.objects.create(name="数据平台部", code="DATA")

        cls.cluster_a1 = Cluster.objects.create(
            department=cls.dept_a, name="核心交易库", code="core-trade"
        )
        cls.cluster_a2 = Cluster.objects.create(
            department=cls.dept_a, name="订单库", code="order"
        )
        cls.cluster_b1 = Cluster.objects.create(
            department=cls.dept_b, name="数仓", code="dw"
        )
        # 一个没有任何实例的集群，用于验证统计口径是否补零
        cls.cluster_empty = Cluster.objects.create(
            department=cls.dept_b, name="空集群", code="empty"
        )

    def create_instance(self, cluster=None, name="inst-1", host="127.0.0.1", port=3306, **kwargs):
        instance = DBInstance(
            cluster=cluster or self.cluster_a1,
            name=name,
            host=host,
            port=port,
            username=kwargs.pop("username", "dbuser"),
            **kwargs,
        )
        CredentialService.set_password(instance, "initial-password-123")
        instance.save()
        return instance
