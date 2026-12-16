"""开发环境配置：SQLite + 本地 Redis，DEBUG 打开。"""

from .base import *  # noqa: F401,F403
from .base import env_bool, env_list

DEBUG = True

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "127.0.0.1,localhost,0.0.0.0") + ["*"]

# 开发环境允许浏览 DRF 的可视化接口页面
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = [  # noqa: F405
    "rest_framework.renderers.JSONRenderer",
    "rest_framework.renderers.BrowsableAPIRenderer",
]

# 开发环境若未配置密钥，自动生成一个临时密钥，避免启动即失败
# 注意：临时密钥重启后会变化，已加密的历史数据将无法解密，
# 因此 .env.example 中已提供固定密钥，正常流程会从 .env 读取。
if not FIELD_ENCRYPTION_KEY:  # noqa: F405
    from cryptography.fernet import Fernet

    FIELD_ENCRYPTION_KEY = Fernet.generate_key().decode()
    import warnings

    warnings.warn(
        "未设置 FIELD_ENCRYPTION_KEY，已生成临时密钥；"
        "重启后历史加密数据将无法解密，请在 .env 中配置固定密钥。",
        RuntimeWarning,
        stacklevel=1,
    )

# 开发环境放宽 CORS 类限制（如后续接入前端）
if env_bool("CELERY_TASK_ALWAYS_EAGER", False):
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True
