"""TCP 端口连通性探测。

为什么放在 service 层：
    探测能力既被 HTTP 接口调用（``POST /instances/{id}/probe/``），
    也可能被未来的巡检任务调用，因此不能写进 view。

为什么同步执行而不是丢给 Celery：
    题目语义是「探测某个实例是否 TCP 端口可达」，属于即时查询。
    异步化会逼调用方轮询，反而更复杂。代价是请求会被 socket 超时阻塞，
    因此强制设置超时（默认 2.5s，可配置），且超时值必须有上限。

为什么用 socket 而不是 ping / telnet 子进程：
    - 不依赖操作系统工具，跨平台一致
    - 不受 ICMP 被防火墙屏蔽影响（很多内网禁 ping 但端口是通的）
    - 无子进程开销，无命令注入风险
"""

from __future__ import annotations

import errno
import logging
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from django.conf import settings
from django.utils import timezone

from apps.common.exceptions import ProbeError

logger = logging.getLogger("apps.instances.services.probe")

# 超时上限，防止配置失误导致请求长时间挂起
MAX_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class ProbeResult:
    """探测结果。

    不直接返回 bool，是因为调用方通常还需要耗时与失败原因：
    只给 True/False 会让「连接被拒绝」和「超时」无法区分，排障时缺少关键信息。
    """

    reachable: bool
    host: str
    port: int
    latency_ms: float
    error_code: str | None = None
    error_message: str | None = None
    checked_at: str = field(default_factory=lambda: timezone.now().isoformat())

    def as_dict(self) -> dict:
        return {
            "reachable": self.reachable,
            "host": self.host,
            "port": self.port,
            "latency_ms": round(self.latency_ms, 2),
            "error_code": self.error_code,
            "error_message": self.error_message,
            "checked_at": self.checked_at,
        }


# 把 OSError 的 errno 映射为稳定的错误码，便于前端分支判断
_ERRNO_MAP = {
    errno.ECONNREFUSED: ("connection_refused", "目标端口拒绝连接（服务可能未启动）"),
    errno.ETIMEDOUT: ("timeout", "连接超时（网络不通或被防火墙拦截）"),
    errno.EHOSTUNREACH: ("host_unreachable", "主机不可达"),
    errno.ENETUNREACH: ("network_unreachable", "网络不可达"),
    errno.EHOSTDOWN: ("host_down", "主机已关闭"),
    errno.EACCES: ("permission_denied", "本地权限不足，禁止发起该连接"),
}


class ProbeService:
    """实例端口探测服务。"""

    def __init__(self, timeout: float | None = None):
        raw_timeout = timeout if timeout is not None else getattr(
            settings, "PROBE_TIMEOUT", 2.5
        )
        self.timeout = self._normalize_timeout(raw_timeout)

    @staticmethod
    def _normalize_timeout(value: float) -> float:
        """校验并收敛超时值，防止非法配置导致阻塞或空转。"""
        try:
            timeout = float(value)
        except (TypeError, ValueError):
            timeout = 2.5
        if timeout <= 0:
            timeout = 2.5
        return min(timeout, MAX_TIMEOUT_SECONDS)

    def probe(self, host: str, port: int) -> ProbeResult:
        """探测 host:port 是否可建立 TCP 连接。

        纯函数式接口：只依赖入参，不碰 ORM，便于单测与复用。
        """
        self._validate(host, port)

        started_at = time.perf_counter()
        try:
            with socket.create_connection((host, int(port)), timeout=self.timeout):
                latency_ms = (time.perf_counter() - started_at) * 1000.0
                return ProbeResult(
                    reachable=True,
                    host=host,
                    port=int(port),
                    latency_ms=latency_ms,
                )
        except socket.timeout:
            return self._failure(
                host, port, started_at, "timeout", "连接超时（网络不通或被防火墙拦截）"
            )
        except socket.gaierror as exc:
            return self._failure(
                host, port, started_at, "dns_error", f"域名解析失败：{exc}"
            )
        except OSError as exc:
            code, message = _ERRNO_MAP.get(
                exc.errno, ("connection_error", f"连接失败：{exc.strerror or exc}")
            )
            return self._failure(host, port, started_at, code, message)

    def probe_instance(self, instance) -> ProbeResult:
        """探测某个 DBInstance，并把结果回写到实例上。

        供单条探测接口使用（HTTP 同步链路）。
        批量巡检请用 ``probe_many`` + ``apply_result``，不要在线程池里调本方法
        ——多线程写 SQLite 会锁表。
        """
        result = self.probe(instance.host, instance.port)
        self.apply_result(instance, result)
        logger.info(
            "探测实例 %s(%s:%s) 结果=%s 耗时=%.2fms",
            instance.name,
            instance.host,
            instance.port,
            "可达" if result.reachable else "不可达",
            result.latency_ms,
        )
        return result

    def _failure(
        self, host: str, port: int, started_at: float, code: str, message: str
    ) -> ProbeResult:
        return ProbeResult(
            reachable=False,
            host=host,
            port=int(port),
            latency_ms=(time.perf_counter() - started_at) * 1000.0,
            error_code=code,
            error_message=message,
        )

    def probe_many(self, instances: list, max_workers: int = 16) -> list[tuple[object, ProbeResult | None, Exception | None]]:
        """并发探测多个实例的端口，**只做网络探测，不写数据库**。

        返回 (实例, 结果, 异常) 三元组列表，由调用方负责回写。

        为什么必须把「探测」和「回写」分开：
            SQLite 在多线程并发写时会抛 "database table is locked"。
            网络探测是 IO 密集型，可以安全并发；数据库写入必须串行。
            把两者混在同一个线程池任务里，会直接触发锁表错误。

        为什么用线程池而不是 asyncio：
            socket.create_connection 是阻塞 IO，线程池改造成本最低，
            不引入 async 框架依赖；GIL 对阻塞 IO 影响很小。

        为什么把异常一起返回而不是抛出：
            单个实例探测失败（DNS 解析异常、参数非法等）不应中断整批，
            由调用方决定如何记录。异常与「不可达」是两回事，需要分开统计。
        """
        if not instances:
            return []

        # 线程数不超过实例数，避免创建无意义的空线程
        workers = max(1, min(max_workers, len(instances)))

        def _run(instance):
            try:
                return instance, self.probe(instance.host, instance.port), None
            except Exception as exc:  # noqa: BLE001 单条异常交由调用方处理
                return instance, None, exc

        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(_run, instances))

    @staticmethod
    def apply_result(instance, result: ProbeResult) -> None:
        """把探测结果回写到实例。串行调用，不要放进线程池。"""
        instance.last_probe_at = timezone.now()
        instance.last_probe_ok = result.reachable
        instance.last_probe_latency_ms = result.latency_ms
        instance.status = (
            instance.Status.ONLINE if result.reachable else instance.Status.OFFLINE
        )
        instance.save(
            update_fields=[
                "last_probe_at",
                "last_probe_ok",
                "last_probe_latency_ms",
                "status",
                "updated_at",
            ]
        )

    @staticmethod
    def _validate(host: str, port: int) -> None:
        if not host or not str(host).strip():
            raise ProbeError("主机地址不能为空")
        if not isinstance(port, int) or not (0 < port < 65536):
            raise ProbeError("端口必须是 1-65535 之间的整数", detail={"port": port})
