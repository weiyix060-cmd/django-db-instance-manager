"""实例凭证（账号密码）管理。

职责边界：
    本服务只负责「生成密码 / 加密落库 / 解密读取 / 批量轮换」，
    不决定「什么时候轮换」——那是 Beat 调度的事。
    这样 12 小时轮换、手动触发单条轮换、未来改成 8 小时，都复用同一份逻辑。

关键设计：
1. 密码用 ``secrets`` 而非 ``random``：``random`` 是 Mersenne Twister，
   可被预测；``secrets`` 走操作系统的密码学安全随机源。
2. 轮换做「增量筛选」而非全表扫描：只处理 last_rotated_at 为空或早于阈值的记录。
   这样 Beat 漏跑一次，下次运行能自愈，且不会重复轮换刚换过的实例。
3. 批量落库用 ``bulk_update``，避免 N 条记录 N 次 UPDATE。
4. 明文密码只在内存中短暂存在，函数返回前即丢弃，绝不进日志。
"""

from __future__ import annotations

import logging
import secrets
import string
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.common.crypto import decrypt, encrypt, mask_secret
from apps.instances.models import DBInstance

logger = logging.getLogger("apps.instances.services.credential")

# 密码字符集：去掉容易混淆的 0/O/1/l/I，降低人工抄录错误
PASSWORD_ALPHABET = string.ascii_letters + string.digits
AMBIGUOUS_CHARS = set("0O1lI")
SAFE_ALPHABET = "".join(ch for ch in PASSWORD_ALPHABET if ch not in AMBIGUOUS_CHARS)

DEFAULT_PASSWORD_LENGTH = 24
MIN_PASSWORD_LENGTH = 16
MAX_PASSWORD_LENGTH = 128


@dataclass
class RotationSummary:
    """轮换结果汇总，供任务日志与返回值使用。"""

    scanned: int = 0
    rotated: int = 0
    skipped: int = 0
    failed: int = 0
    batch_size: int = 0

    def as_dict(self) -> dict:
        return {
            "scanned": self.scanned,
            "rotated": self.rotated,
            "skipped": self.skipped,
            "failed": self.failed,
            "batch_size": self.batch_size,
        }


class CredentialService:
    """凭证生成、加解密与轮换。"""

    def __init__(self, rotate_hours: int | None = None):
        self.rotate_hours = rotate_hours or getattr(
            settings, "CREDENTIAL_ROTATE_HOURS", 12
        )

    # -- 密码生成 ----------------------------------------------------------
    @staticmethod
    def generate_password(length: int = DEFAULT_PASSWORD_LENGTH) -> str:
        """生成随机密码。

        用 ``secrets.choice`` 从安全随机源逐字符取样。
        注意 ``secrets.token_urlsafe`` 更快但会产生 ``-``/``_``，
        部分数据库连接串对特殊字符需要额外转义，这里直接用字母数字更稳。
        """
        length = max(MIN_PASSWORD_LENGTH, min(int(length), MAX_PASSWORD_LENGTH))
        return "".join(secrets.choice(SAFE_ALPHABET) for _ in range(length))

    # -- 加解密 ------------------------------------------------------------
    @staticmethod
    def set_password(instance: DBInstance, plaintext: str) -> None:
        """设置明文密码（内部加密后存入 ``password_encrypted``）。

        不自动 save，交由调用方决定是否批量提交，避免一次请求多次写库。
        """
        instance.password_encrypted = encrypt(plaintext)
        instance.last_rotated_at = timezone.now()

    @staticmethod
    def get_password(instance: DBInstance) -> str:
        """解密取回明文密码。仅用于「查看凭证」接口与真实连接场景。"""
        return decrypt(instance.password_encrypted)

    # -- 轮换 --------------------------------------------------------------
    def rotate_one(self, instance: DBInstance, *, save: bool = True) -> str:
        """轮换单个实例的密码，返回新明文密码（调用方负责不落日志）。"""
        new_password = self.generate_password()
        self.set_password(instance, new_password)
        if save:
            instance.save(update_fields=["password_encrypted", "last_rotated_at", "updated_at"])
        logger.info(
            "实例 %s(%s) 密码已轮换，新密码=%s",
            instance.name,
            instance.pk,
            mask_secret(new_password),
        )
        return new_password

    def rotate_due_credentials(
        self, *, batch_size: int = 500, dry_run: bool = False
    ) -> RotationSummary:
        """批量轮换「已到期」的实例密码。

        到期判定：``last_rotated_at`` 为空，或早于 (now - rotate_hours)。
        """
        threshold = timezone.now() - timedelta(hours=self.rotate_hours)

        # 到期判定：从未轮换过，或上次轮换早于阈值
        queryset = DBInstance.objects.filter(is_active=True).filter(
            Q(last_rotated_at__isnull=True) | Q(last_rotated_at__lt=threshold)
        )
        summary = RotationSummary(batch_size=batch_size)

        # 用 values_list 只取主键，避免把整行大字段（含密文）读进内存
        pending_ids = list(queryset.values_list("id", flat=True))
        summary.scanned = len(pending_ids)
        summary.skipped = (
            DBInstance.objects.filter(is_active=True).count() - summary.scanned
        )

        if dry_run:
            logger.info("dry-run 模式，待轮换 %s 条，不写库", summary.scanned)
            return summary

        for start in range(0, len(pending_ids), batch_size):
            chunk = pending_ids[start : start + batch_size]
            summary.rotated += self._rotate_chunk(chunk, summary)

        logger.info("密码轮换完成：%s", summary.as_dict())
        return summary

    def _rotate_chunk(self, ids: list[int], summary: RotationSummary) -> int:
        """轮换一批实例，单条失败不影响整批。"""
        rotated = 0
        instances = list(DBInstance.objects.filter(id__in=ids))
        now = timezone.now()

        for instance in instances:
            try:
                instance.password_encrypted = encrypt(self.generate_password())
                instance.last_rotated_at = now
                # bulk_update 不会触发 auto_now，必须手动赋值，
                # 否则 updated_at 会被写回旧值（字段在列表里但不生效）
                instance.updated_at = now
                rotated += 1
            except Exception:  # noqa: BLE001 单条失败不中断整批
                summary.failed += 1
                logger.exception("实例 %s 密码轮换失败", instance.pk)

        if instances:
            with transaction.atomic():
                DBInstance.objects.bulk_update(
                    instances,
                    ["password_encrypted", "last_rotated_at", "updated_at"],
                    batch_size=200,
                )
        return rotated

    def rotate_by_id(self, instance_id: int) -> str:
        """手动轮换指定实例，供管理命令/接口按需触发。"""
        instance = DBInstance.objects.select_related("cluster").get(pk=instance_id)
        return self.rotate_one(instance)
