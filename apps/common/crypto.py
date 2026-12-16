"""敏感字段对称加解密。

为什么用对称加密而不是哈希：
    数据库实例的密码必须能被还原出来用于真实连接，哈希不可逆，因此只能对称加密。

为什么选 Fernet：
    - AES-128-CBC + HMAC-SHA256，自带完整性校验，密文被篡改会在解密时抛错
    - 带时间戳，未来如需支持密钥轮换可直接用 ``MultiFernet``
    - 属于 ``cryptography`` 官方高层 API，不自己拼 AES 参数

密钥管理：
    密钥从 ``settings.FIELD_ENCRYPTION_KEY`` 读取（最终来自 .env / 环境变量），
    绝不硬编码在代码库中。``.env`` 已在 .gitignore 中排除。
"""

from __future__ import annotations

import logging
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)


class DecryptionError(Exception):
    """解密失败（密钥不匹配或密文被篡改）。"""


@lru_cache(maxsize=1)
def get_fernet() -> Fernet:
    """返回进程内单例 Fernet 实例。

    密钥非法时立即抛错而不是等到首次加解密，属于 fail-fast 设计：
    配置错误应该在启动阶段暴露，而不是在跑批任务中途。
    """
    key = getattr(settings, "FIELD_ENCRYPTION_KEY", "") or ""
    if not key:
        raise ImproperlyConfigured(
            "FIELD_ENCRYPTION_KEY 未配置。请生成密钥并写入 .env：\n"
            '  python -c "from cryptography.fernet import Fernet; '
            'print(Fernet.generate_key().decode())"'
        )
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured(
            "FIELD_ENCRYPTION_KEY 格式非法，必须是 base64 编码的 32 字节密钥。"
        ) from exc


def encrypt(plaintext: str) -> str:
    """加密明文，返回可直接存库的字符串。空值原样返回。"""
    if plaintext is None:
        raise ValueError("encrypt() 不接受 None，请使用空字符串表示无值")
    if plaintext == "":
        return ""
    return get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt(ciphertext: str) -> str:
    """解密密文。空值原样返回；密钥错误或密文损坏抛 DecryptionError。"""
    if ciphertext is None:
        raise ValueError("decrypt() 不接受 None")
    if ciphertext == "":
        return ""
    try:
        return get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        logger.error("敏感字段解密失败，可能是密钥变更或密文损坏")
        raise DecryptionError("解密失败：密钥不匹配或密文已损坏") from exc


def mask_secret(plaintext: str, keep: int = 2) -> str:
    """生成脱敏展示串，如 ``ab******yz``，用于日志与审计，避免明文外泄。"""
    if not plaintext:
        return ""
    if len(plaintext) <= keep * 2:
        return "*" * len(plaintext)
    return f"{plaintext[:keep]}{'*' * 6}{plaintext[-keep:]}"
