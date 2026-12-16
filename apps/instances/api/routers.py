"""自定义 API 根路由。

默认的 ``DefaultRouter`` 会在 ``/api/`` 生成一个 Api Root 页面，
但描述文字是固定的 "The default basic root view for DefaultRouter"，
对使用者没有信息量。这里替换掉根视图，让接口目录页自带使用说明。

实现方式：DRF 的 Api Root 页面描述取自视图类的 docstring，
因此继承 ``APIRootView`` 并覆写 docstring 即可，无需改模板。
"""

from __future__ import annotations

from rest_framework.routers import APIRootView as DRFApiRootView
from rest_framework.routers import DefaultRouter


class ApiRootView(DRFApiRootView):
    """数据库实例管理系统 · 接口目录

    点击下方链接进入各组接口。进入某个实例的详情页后，页面底部可直接调用
    probe（TCP 端口探测）、rotate-credential（轮换密码）、
    reveal-credential（查看明文凭证）三个操作。
    """


class ApiRouter(DefaultRouter):
    """使用带说明文字的 Api Root 视图。"""

    APIRootView = ApiRootView
