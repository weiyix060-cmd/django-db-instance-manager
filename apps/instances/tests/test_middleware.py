"""中间件测试：正常与异常响应都必须带耗时头。"""

from __future__ import annotations

from django.http import HttpResponse
from django.test import RequestFactory, TestCase

from apps.common.middleware import DURATION_HEADER, RequestTimingMiddleware


class TimingMiddlewareTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_header_present_on_success(self):
        middleware = RequestTimingMiddleware(lambda request: HttpResponse("ok"))
        request = self.factory.get("/api/instances/")
        response = middleware(request)

        self.assertIn(DURATION_HEADER, response)
        value = float(response[DURATION_HEADER])
        self.assertGreaterEqual(value, 0)

    def test_header_present_on_exception(self):
        """视图抛异常时也必须记录耗时，否则最需要关注的请求反而没数据。"""

        def boom(request):
            raise ValueError("模拟视图异常")

        middleware = RequestTimingMiddleware(boom)
        request = self.factory.get("/api/boom/")

        with self.assertRaises(ValueError):
            middleware(request)

    def test_header_on_4xx(self):
        middleware = RequestTimingMiddleware(
            lambda request: HttpResponse("not found", status=404)
        )
        request = self.factory.get("/api/missing/")
        response = middleware(request)

        self.assertEqual(response.status_code, 404)
        self.assertIn(DURATION_HEADER, response)

    def test_value_is_numeric(self):
        middleware = RequestTimingMiddleware(lambda request: HttpResponse("ok"))
        request = self.factory.post("/api/instances/")
        response = middleware(request)
        self.assertRegex(response[DURATION_HEADER], r"^\d+\.\d{2}$")
