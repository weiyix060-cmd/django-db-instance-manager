"""配置包的初始化模块。

在此导入 Celery 应用，确保 Django 启动时 Celery 已被加载，
使得 ``@shared_task`` 能绑定到正确的 app 上。
"""

from .celery import app as celery_app

__all__ = ("celery_app",)
