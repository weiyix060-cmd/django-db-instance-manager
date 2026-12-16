"""凭证相关接口的权限控制。

笔试题默认放开权限（AllowAny），但凭证查看属于高危操作，
单独抽一个权限类，便于生产环境替换为更严格的策略。
"""

from rest_framework.permissions import BasePermission


class CanRevealCredential(BasePermission):
    """查看明文凭证的权限。

    当前实现：仅 staff 用户可查看。
    生产环境建议再叠加二次认证（如 OTP）与审批流。
    """

    message = "仅管理员可查看实例明文凭证"

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        return bool(user and user.is_authenticated and user.is_staff)
