"""请求耗时统计中间件。

设计要点：
1. 放在 MIDDLEWARE 最外层，覆盖后续所有中间件与视图的耗时。
2. 用 ``time.perf_counter()`` 而非 ``time.time()``：单调时钟，不受系统时间
   调整（NTP 校准、夏令时）影响，测耗时更准确。
3. 用 ``try/finally`` 保证异常响应（4xx/5xx）同样记录耗时，
   否则 500 请求的耗时永远缺失，排查性能问题时会漏掉最需要关注的请求。
4. 耗时同时写入日志与响应头 ``X-Request-Duration-Ms``，
   让验证成本降到最低（curl -i 即可看到）。
"""

from __future__ import annotations

import logging
import time

logger = logging.getLogger("apps.common.middleware")

# 响应头名称，供前端/运维直接读取
DURATION_HEADER = "X-Request-Duration-Ms"

# 超过该阈值的请求以 WARNING 级别记录，便于发现慢接口
SLOW_REQUEST_THRESHOLD_MS = 1000.0


class RequestTimingMiddleware:
    """统计每个请求的耗时并写入日志与响应头。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started_at = time.perf_counter()
        response = None
        try:
            response = self.get_response(request)
            return response
        finally:
            elapsed_ms = (time.perf_counter() - started_at) * 1000.0
            self._attach_header(response, elapsed_ms)
            self._log(request, response, elapsed_ms)

    @staticmethod
    def _attach_header(response, elapsed_ms: float) -> None:
        """把耗时写入响应头。response 为 None 时（极少数异常路径）跳过。"""
        if response is not None:
            response[DURATION_HEADER] = f"{elapsed_ms:.2f}"

    @staticmethod
    def _log(request, response, elapsed_ms: float) -> None:
        status_code = getattr(response, "status_code", 500)
        payload = {
            "method": request.method,
            "path": request.path,
            "status": status_code,
            "duration_ms": round(elapsed_ms, 2),
            "query_count": None,  # 预留：接入 connection.queries 后可统计 SQL 条数
        }
        if elapsed_ms >= SLOW_REQUEST_THRESHOLD_MS:
            logger.warning(
                "慢请求 %s %s -> %s 耗时 %.2fms",
                request.method,
                request.path,
                status_code,
                elapsed_ms,
                extra={"payload": payload},
            )
        else:
            logger.info(
                "%s %s -> %s 耗时 %.2fms",
                request.method,
                request.path,
                status_code,
                elapsed_ms,
                extra={"payload": payload},
            )
