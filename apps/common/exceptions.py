"""统一异常处理：把服务层异常映射为一致的错误响应结构。

响应体统一为::

    {"code": "probe_failed", "message": "...", "detail": {...}}

这样前端只需判断 ``code``，不必解析 DRF 默认的多形态错误结构。
"""

from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger("apps.common.exceptions")


class ServiceError(Exception):
    """服务层业务异常的基类。

    ``code`` 供前端分支判断，``http_status`` 决定响应码。
    """

    code = "service_error"
    http_status = status.HTTP_400_BAD_REQUEST

    def __init__(self, message: str, *, detail: dict | None = None):
        super().__init__(message)
        self.message = message
        self.detail = detail or {}


class ProbeError(ServiceError):
    """探测过程本身出错（参数非法、目标格式错误等）。"""

    code = "probe_failed"


class CredentialError(ServiceError):
    """凭证生成/解密失败。"""

    code = "credential_error"


class StatisticsError(ServiceError):
    """统计任务执行失败。"""

    code = "statistics_error"


def api_exception_handler(exc, context):
    """DRF 全局异常处理器。"""
    if isinstance(exc, ServiceError):
        logger.warning("业务异常 %s: %s", exc.code, exc.message)
        return Response(
            {"code": exc.code, "message": exc.message, "detail": exc.detail},
            status=exc.http_status,
        )

    response = drf_exception_handler(exc, context)
    if response is None:
        # 未被 DRF 处理的异常（如数据库错误）交给 Django 兜底，但先记日志
        logger.exception("未捕获异常")
        return None

    # 把 DRF 默认结构规整成统一格式，同时保留原始字段错误
    raw = response.data
    if isinstance(raw, dict) and "detail" in raw and len(raw) == 1:
        message = str(raw["detail"])
        detail = {}
    elif isinstance(raw, dict):
        message = "参数校验失败"
        detail = raw
    else:
        message = str(raw)
        detail = {}

    response.data = {"code": "request_error", "message": message, "detail": detail}
    return response
