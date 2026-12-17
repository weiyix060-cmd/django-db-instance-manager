"""凭证服务测试：密码生成、加密落库、轮换幂等、增量筛选。"""

from __future__ import annotations

import time
from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from apps.instances.services.credential import CredentialService
from apps.instances.tests.base import BaseDataTestCase


class PasswordGenerationTests(BaseDataTestCase):
    def test_length_and_charset(self):
        password = CredentialService.generate_password()
        self.assertEqual(len(password), 24)
        self.assertFalse(set(password) & set("0O1lI"), "不应包含易混淆字符")

    def test_length_is_clamped(self):
        self.assertEqual(len(CredentialService.generate_password(4)), 16)
        self.assertEqual(len(CredentialService.generate_password(999)), 128)

    def test_uniqueness(self):
        """连续生成 200 个密码不应重复（验证用的是安全随机源）。"""
        passwords = {CredentialService.generate_password() for _ in range(200)}
        self.assertEqual(len(passwords), 200)


class CredentialStorageTests(BaseDataTestCase):
    def test_password_encrypted_at_rest(self):
        instance = self.create_instance()
        self.assertNotEqual(instance.password_encrypted, "initial-password-123")
        self.assertEqual(
            CredentialService.get_password(instance), "initial-password-123"
        )

    def test_set_password_updates_rotated_at(self):
        instance = self.create_instance()
        before = instance.last_rotated_at
        service = CredentialService()
        service.rotate_one(instance)
        instance.refresh_from_db()
        self.assertGreater(instance.last_rotated_at, before)


class RotationTests(BaseDataTestCase):
    def setUp(self):
        self.service = CredentialService(rotate_hours=12)

    def test_rotate_only_due_instances(self):
        """刚轮换过的实例不应被再次轮换。"""
        fresh = self.create_instance(name="fresh", port=3306)
        stale = self.create_instance(name="stale", port=3307)
        # 把 stale 的轮换时间推到 13 小时前
        stale.last_rotated_at = timezone.now() - timedelta(hours=13)
        stale.save(update_fields=["last_rotated_at"])

        old_cipher_fresh = fresh.password_encrypted
        summary = self.service.rotate_due_credentials()

        fresh.refresh_from_db()
        stale.refresh_from_db()
        self.assertEqual(summary.rotated, 1)
        self.assertEqual(fresh.password_encrypted, old_cipher_fresh)
        self.assertNotEqual(stale.password_encrypted, old_cipher_fresh)

    def test_null_rotated_at_is_due(self):
        instance = self.create_instance()
        instance.last_rotated_at = None
        instance.save(update_fields=["last_rotated_at"])
        summary = self.service.rotate_due_credentials()
        self.assertEqual(summary.rotated, 1)

    def test_inactive_instance_skipped(self):
        instance = self.create_instance(is_active=False)
        summary = self.service.rotate_due_credentials()
        self.assertEqual(summary.rotated, 0)
        instance.refresh_from_db()
        self.assertEqual(
            CredentialService.get_password(instance), "initial-password-123"
        )

    def test_dry_run_does_not_write(self):
        instance = self.create_instance()
        # 刚创建的实例 last_rotated_at 为当前时间，需显式置空才算「到期」
        instance.last_rotated_at = None
        instance.save(update_fields=["last_rotated_at"])
        before = instance.password_encrypted

        summary = self.service.rotate_due_credentials(dry_run=True)

        self.assertEqual(summary.scanned, 1)
        self.assertEqual(summary.rotated, 0)
        instance.refresh_from_db()
        self.assertEqual(instance.password_encrypted, before)

    def test_batch_size_respected(self):
        for index in range(5):
            instance = self.create_instance(name=f"inst-{index}", port=3400 + index)
            instance.last_rotated_at = None
            instance.save(update_fields=["last_rotated_at"])
        summary = self.service.rotate_due_credentials(batch_size=2)
        self.assertEqual(summary.rotated, 5)
        self.assertEqual(summary.batch_size, 2)

    def test_rotate_by_id(self):
        instance = self.create_instance()
        before = instance.password_encrypted
        new_password = self.service.rotate_by_id(instance.pk)
        instance.refresh_from_db()
        self.assertNotEqual(instance.password_encrypted, before)
        self.assertEqual(CredentialService.get_password(instance), new_password)

    @override_settings(CREDENTIAL_ROTATE_HOURS=8)
    def test_rotate_hours_from_settings(self):
        service = CredentialService()
        self.assertEqual(service.rotate_hours, 8)
        instance = self.create_instance()
        instance.last_rotated_at = timezone.now() - timedelta(hours=9)
        instance.save(update_fields=["last_rotated_at"])
        summary = service.rotate_due_credentials()
        self.assertEqual(summary.rotated, 1)

    def test_bulk_rotation_updates_updated_at(self):
        """回归测试：bulk_update 不触发 auto_now。

        批量轮换把 updated_at 放进了字段列表，但若不手动赋值，
        写回的会是旧值——字段在列表里却不生效，属于静默失效。
        """
        instance = self.create_instance()
        instance.last_rotated_at = None
        instance.save(update_fields=["last_rotated_at"])
        instance.refresh_from_db()
        before = instance.updated_at

        time.sleep(1.05)  # 确保时间戳有可分辨的差异
        self.service.rotate_due_credentials()

        instance.refresh_from_db()
        self.assertGreater(instance.updated_at, before)
