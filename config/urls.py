"""根路由。

只做 include，不写具体业务路由；各 app 自带 api/urls.py。
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.instances.api.urls")),
]
