"""API 测试：CRUD、密码不外露、探测接口、统计接口。"""

from __future__ import annotations

from datetime import date
from unittest.mock import patch

from rest_framework import status
from rest_framework.test import APITestCase

from apps.instances.models import DBInstance, Department
from apps.instances.services.credential import CredentialService
from apps.instances.tests.base import BaseDataTestCase


class DepartmentApiTests(BaseDataTestCase, APITestCase):
    url = "/api/departments/"

    def test_list(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)

    def test_create(self):
        response = self.client.post(
            self.url, {"name": "安全部", "code": "SEC"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Department.objects.filter(code="SEC").exists())

    def test_duplicate_code_rejected(self):
        response = self.client.post(
            self.url, {"name": "重复部门", "code": "INFRA"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_delete_blocked_when_clusters_exist(self):
        """部门下仍有集群时应返回 409，而不是让数据库抛 ProtectedError。"""
        response = self.client.delete(f"{self.url}{self.dept_a.pk}/")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["code"], "department_in_use")

    def test_delete_allowed_when_empty(self):
        dept = Department.objects.create(name="空部门", code="EMPTY")
        response = self.client.delete(f"{self.url}{dept.pk}/")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)


class ClusterApiTests(BaseDataTestCase, APITestCase):
    url = "/api/clusters/"

    def test_filter_by_department(self):
        response = self.client.get(self.url, {"department": self.dept_a.pk})
        self.assertEqual(response.data["count"], 2)

    def test_filter_by_engine(self):
        response = self.client.get(self.url, {"engine": "mysql"})
        self.assertEqual(response.data["count"], 4)

    def test_duplicate_code_in_same_department_rejected(self):
        response = self.client.post(
            self.url,
            {"department": self.dept_a.pk, "name": "重复", "code": "core-trade"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("code", response.data["detail"])

    def test_same_code_in_different_department_allowed(self):
        response = self.client.post(
            self.url,
            {"department": self.dept_b.pk, "name": "同名不同部门", "code": "core-trade"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)


class DBInstanceApiTests(BaseDataTestCase, APITestCase):
    url = "/api/instances/"

    def test_create_with_password_never_returns_it(self):
        """创建后响应体中不得出现明文或密文字段。"""
        payload = {
            "cluster": self.cluster_a1.pk,
            "name": "new-inst",
            "host": "10.0.0.9",
            "port": 3306,
            "username": "root",
            "password": "super-secret-pwd",
        }
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        body = str(response.data)
        self.assertNotIn("super-secret-pwd", body)
        self.assertNotIn("password", response.data)
        self.assertNotIn("password_encrypted", response.data)

    def test_list_never_exposes_password(self):
        self.create_instance(name="i1", port=3306)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("password", str(response.data))
        self.assertNotIn("password_encrypted", str(response.data))

    def test_password_is_encrypted_in_db(self):
        payload = {
            "cluster": self.cluster_a1.pk,
            "name": "enc-inst",
            "host": "10.0.0.10",
            "port": 3306,
            "username": "root",
            "password": "plain-password",
        }
        self.client.post(self.url, payload, format="json")
        instance = DBInstance.objects.get(name="enc-inst")
        self.assertNotEqual(instance.password_encrypted, "plain-password")
        self.assertEqual(CredentialService.get_password(instance), "plain-password")

    def test_duplicate_host_port_rejected(self):
        self.create_instance(name="i1", host="10.0.0.1", port=3306)
        payload = {
            "cluster": self.cluster_a2.pk,
            "name": "i2",
            "host": "10.0.0.1",
            "port": 3306,
            "username": "root",
        }
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("host", response.data["detail"])

    def test_filter_by_department_code(self):
        self.create_instance(cluster=self.cluster_a1, name="i1", port=3306)
        response = self.client.get(self.url, {"department_code": "INFRA"})
        self.assertEqual(response.data["count"], 1)


class ProbeApiTests(BaseDataTestCase, APITestCase):
    def test_probe_reachable(self):
        instance = self.create_instance(name="probe-ok", port=3306)
        from unittest.mock import MagicMock

        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)

        with patch("socket.create_connection", return_value=mock_conn):
            response = self.client.post(f"/api/instances/{instance.pk}/probe/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["reachable"])
        instance.refresh_from_db()
        self.assertTrue(instance.last_probe_ok)
        self.assertEqual(instance.status, DBInstance.Status.ONLINE)

    def test_probe_unreachable(self):
        instance = self.create_instance(name="probe-fail", port=3306)
        from unittest.mock import MagicMock

        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)

        with patch("socket.create_connection", return_value=mock_conn):
            ok = self.client.post(f"/api/instances/{instance.pk}/probe/")
        self.assertTrue(ok.data["reachable"])

        import errno

        with patch(
            "socket.create_connection",
            side_effect=OSError(errno.ECONNREFUSED, "refused"),
        ):
            response = self.client.post(f"/api/instances/{instance.pk}/probe/")

        self.assertFalse(response.data["reachable"])
        self.assertEqual(response.data["error_code"], "connection_refused")
        instance.refresh_from_db()
        self.assertEqual(instance.status, DBInstance.Status.OFFLINE)

    def test_probe_404(self):
        response = self.client.post("/api/instances/99999/probe/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class CredentialApiTests(BaseDataTestCase, APITestCase):
    def test_rotate_returns_masked_only(self):
        instance = self.create_instance(name="rot", port=3306)
        response = self.client.post(
            f"/api/instances/{instance.pk}/rotate-credential/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("password_masked", response.data)
        self.assertNotIn("password", response.data)
        self.assertIn("*", response.data["password_masked"])

    def test_reveal_returns_plaintext(self):
        instance = self.create_instance(name="rev", port=3306)
        response = self.client.post(
            f"/api/instances/{instance.pk}/reveal-credential/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["password"], "initial-password-123")


class StatApiTests(BaseDataTestCase, APITestCase):
    def test_rebuild_and_list(self):
        self.create_instance(cluster=self.cluster_a1, name="i1", port=3306)
        response = self.client.post(
            "/api/stats/rebuild/", {"stat_date": "2026-12-15"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["created"], 4)

        listing = self.client.get("/api/stats/", {"stat_date": "2026-12-15"})
        self.assertEqual(listing.data["count"], 4)

    def test_rebuild_invalid_date(self):
        response = self.client.post(
            "/api/stats/rebuild/", {"stat_date": "2026/12/15"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], "invalid_date")

    def test_rebuild_defaults_to_yesterday(self):
        response = self.client.post("/api/stats/rebuild/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        from datetime import timedelta

        yesterday = (date.today() - timedelta(days=1)).isoformat()
        self.assertEqual(response.data["stat_date"], yesterday)

    def test_stat_readonly(self):
        """统计接口应为只读，POST 到集合端点应 405。"""
        response = self.client.post("/api/stats/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
