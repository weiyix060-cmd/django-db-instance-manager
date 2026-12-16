"""探测服务测试：用 mock 覆盖可达/拒绝/超时/解析失败四种分支。

不发起真实网络请求，保证测试快且可在离线环境运行。
"""

from __future__ import annotations

import errno
import socket
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.common.exceptions import ProbeError
from apps.instances.services.probe import ProbeService


class ProbeServiceTests(SimpleTestCase):
    def setUp(self):
        self.service = ProbeService(timeout=1.0)

    def test_reachable(self):
        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)
        with patch("socket.create_connection", return_value=mock_conn):
            result = self.service.probe("127.0.0.1", 3306)
        self.assertTrue(result.reachable)
        self.assertIsNone(result.error_code)
        self.assertGreaterEqual(result.latency_ms, 0)

    def test_connection_refused(self):
        error = OSError(errno.ECONNREFUSED, "Connection refused")
        with patch("socket.create_connection", side_effect=error):
            result = self.service.probe("127.0.0.1", 3306)
        self.assertFalse(result.reachable)
        self.assertEqual(result.error_code, "connection_refused")

    def test_timeout(self):
        with patch("socket.create_connection", side_effect=socket.timeout("timed out")):
            result = self.service.probe("10.0.0.1", 3306)
        self.assertFalse(result.reachable)
        self.assertEqual(result.error_code, "timeout")

    def test_dns_error(self):
        with patch(
            "socket.create_connection",
            side_effect=socket.gaierror(-2, "Name or service not known"),
        ):
            result = self.service.probe("no-such-host.invalid", 443)
        self.assertFalse(result.reachable)
        self.assertEqual(result.error_code, "dns_error")

    def test_unknown_oserror(self):
        error = OSError(errno.EIO, "I/O error")
        with patch("socket.create_connection", side_effect=error):
            result = self.service.probe("127.0.0.1", 3306)
        self.assertFalse(result.reachable)
        self.assertEqual(result.error_code, "connection_error")

    def test_invalid_host_raises(self):
        with self.assertRaises(ProbeError):
            self.service.probe("", 3306)

    def test_invalid_port_raises(self):
        with self.assertRaises(ProbeError):
            self.service.probe("127.0.0.1", 70000)

    def test_timeout_is_clamped(self):
        """超时值应被收敛到上限，防止配置失误导致请求长时间挂起。"""
        service = ProbeService(timeout=9999)
        self.assertLessEqual(service.timeout, 10.0)
        self.assertEqual(ProbeService(timeout=-1).timeout, 2.5)
        self.assertEqual(ProbeService(timeout=None).timeout, 2.5)
