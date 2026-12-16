"""加解密工具测试。"""

from __future__ import annotations

from django.test import SimpleTestCase, override_settings

from apps.common.crypto import DecryptionError, decrypt, encrypt, mask_secret


class CryptoRoundTripTests(SimpleTestCase):
    def test_encrypt_decrypt_roundtrip(self):
        plaintext = "p@ssw0rd-中文-🔐"
        ciphertext = encrypt(plaintext)
        self.assertNotEqual(ciphertext, plaintext)
        self.assertEqual(decrypt(ciphertext), plaintext)

    def test_same_plaintext_produces_different_ciphertext(self):
        """Fernet 带随机 IV，同一明文两次加密结果应不同（防重放/比对攻击）。"""
        first = encrypt("same-secret")
        second = encrypt("same-secret")
        self.assertNotEqual(first, second)
        self.assertEqual(decrypt(first), decrypt(second))

    def test_empty_value_passthrough(self):
        self.assertEqual(encrypt(""), "")
        self.assertEqual(decrypt(""), "")

    def test_tampered_ciphertext_raises(self):
        ciphertext = encrypt("secret-value")
        tampered = ciphertext[:-4] + "AAAA"
        with self.assertRaises(DecryptionError):
            decrypt(tampered)

    def test_wrong_key_raises(self):
        ciphertext = encrypt("secret-value")
        other_key = "uA7YbXKc1rQ0mZ8pT2vW4nJ6lH9sG3dF5eR7tY1uI2o="
        with override_settings(FIELD_ENCRYPTION_KEY=other_key):
            # 清掉 lru_cache，确保用新密钥
            from apps.common.crypto import get_fernet

            get_fernet.cache_clear()
            try:
                with self.assertRaises(DecryptionError):
                    decrypt(ciphertext)
            finally:
                get_fernet.cache_clear()

    def test_mask_secret(self):
        self.assertEqual(mask_secret("abcdefgh"), "ab******gh")
        self.assertEqual(mask_secret("ab"), "**")
        self.assertEqual(mask_secret(""), "")
