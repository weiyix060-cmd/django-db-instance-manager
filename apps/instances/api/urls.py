"""API 路由。

使用 DRF Router 自动生成 CRUD 路由，自定义 action 由装饰器声明，
无需手写 path 列表，接口变更时只改视图。
"""

from rest_framework.routers import DefaultRouter

from apps.instances.api.views import (
    ClusterViewSet,
    DailyStatViewSet,
    DBInstanceViewSet,
    DepartmentViewSet,
)

router = DefaultRouter()
router.register("departments", DepartmentViewSet, basename="department")
router.register("clusters", ClusterViewSet, basename="cluster")
router.register("instances", DBInstanceViewSet, basename="instance")
router.register("stats", DailyStatViewSet, basename="stat")

app_name = "instances"

urlpatterns = router.urls
