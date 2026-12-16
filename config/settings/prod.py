"""生产环境配置：强制从环境变量读取敏感配置，启用安全响应头。

启动前必须设置：SECRET_KEY、FIELD_ENCRYPTION_KEY、ALLOWED_HOSTS、DB_*。
"""

import os

from .base import *  # noqa: F401,F403
from .base import env_bool, env_list

DEBUG = False

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS")
if not ALLOWED_HOSTS:
    raise RuntimeError("生产环境必须显式配置 ALLOWED_HOSTS")

# 密钥必须显式提供，禁止回落到默认值
if not SECRET_KEY or SECRET_KEY.startswith("dev-only"):  # noqa: F405
    raise RuntimeError("生产环境必须通过环境变量提供强随机 SECRET_KEY")
if not FIELD_ENCRYPTION_KEY:  # noqa: F405
    raise RuntimeError("生产环境必须提供 FIELD_ENCRYPTION_KEY（Fernet 密钥）")

# ---------------------------------------------------------------------------
# 数据库：PostgreSQL
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "db_instance_manager"),
        "USER": os.getenv("DB_USER", "postgres"),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "127.0.0.1"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "OPTIONS": {"connect_timeout": 10},
    }
}

# ---------------------------------------------------------------------------
# 安全响应头
# ---------------------------------------------------------------------------
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# 生产环境不暴露 DRF 可视化页面
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = [  # noqa: F405
    "rest_framework.renderers.JSONRenderer",
]
REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] = [  # noqa: F405
    "rest_framework.permissions.IsAuthenticated",
]

LOGGING["handlers"]["console"]["level"] = "WARNING"  # noqa: F405
