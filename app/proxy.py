"""Автоподхват локального прокси (HTTP/SOCKS5), запущенного на этом компьютере.

Ручной адрес из настроек всегда важнее автоматически найденного. Если ручной
адрес пуст и автоподхват включён, Sonora ищет прокси на типичных локальных
портах и проверяет, что через него действительно можно подключиться к YouTube.
"""
from __future__ import annotations

import concurrent.futures
import socket
import struct
import threading
import time
from typing import Any, Iterable

_LOCAL_HOST = "127.0.0.1"
_TEST_HOST = "www.youtube.com"
_TEST_PORT = 443

# Типичные порты локальных прокси-клиентов: v2rayN, Clash, Nekoray/sing-box,
# Hiddify, классические HTTP/SOCKS и Tor.
DEFAULT_PORTS: tuple[int, ...] = (
    10808, 10809,       # v2rayN: SOCKS5 и HTTP
    7890, 7891, 7892, 7897,  # Clash / Clash Verge / Mihomo
    1080, 1081, 1086, 1087,  # классические SOCKS/HTTP
    2080, 2081,         # Nekoray / sing-box
    12334,              # Hiddify
    8889, 8118, 3128, 8080, 9050,  # прочие локальные и Tor
)

_FOUND_TTL = 30.0
_NONE_TTL = 8.0
_PROBE_TIMEOUT = 1.3

_cache_lock = threading.Lock()
_cache: dict[str, Any] = {"valid": False, "url": "", "at": 0.0}


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise OSError("Соединение закрыто")
        data += chunk
    return data


def _probe_socks5(port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((_LOCAL_HOST, port), timeout=min(0.5, timeout)) as sock:
            sock.settimeout(timeout)
            sock.sendall(b"\x05\x01\x00")  # SOCKS5, без авторизации
            if _recv_exact(sock, 2) != b"\x05\x00":
                return False
            host = _TEST_HOST.encode("ascii")
            req = b"\x05\x01\x00\x03" + bytes([len(host)]) + host + struct.pack("!H", _TEST_PORT)
            sock.sendall(req)
            rep = _recv_exact(sock, 4)
            if rep[0] != 5 or rep[1] != 0:
                return False
            atyp = rep[3]
            if atyp == 1:  # IPv4
                _recv_exact(sock, 4 + 2)
            elif atyp == 4:  # IPv6
                _recv_exact(sock, 16 + 2)
            elif atyp == 3:  # домен
                length = _recv_exact(sock, 1)[0]
                _recv_exact(sock, length + 2)
            else:
                return False
            return True
    except Exception:  # noqa: BLE001
        return False


def _probe_http(port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((_LOCAL_HOST, port), timeout=min(0.5, timeout)) as sock:
            sock.settimeout(timeout)
            request = (
                f"CONNECT {_TEST_HOST}:{_TEST_PORT} HTTP/1.1\r\n"
                f"Host: {_TEST_HOST}:{_TEST_PORT}\r\n"
                "Proxy-Connection: keep-alive\r\n\r\n"
            ).encode("ascii")
            sock.sendall(request)
            data = b""
            while b"\r\n\r\n" not in data and len(data) < 4096:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                data += chunk
            first = data.split(b"\r\n", 1)[0].decode("latin1", "ignore")
            parts = first.split()
            return len(parts) >= 2 and parts[0].upper().startswith("HTTP/") and parts[1] == "200"
    except Exception:  # noqa: BLE001
        return False


def _probe_port(port: int, timeout: float) -> tuple[int, str]:
    # Сначала SOCKS5: многие «смешанные» порты (Clash, v2rayN) умеют и его,
    # а socks5h заодно решает DNS на стороне прокси.
    if _probe_socks5(port, timeout):
        return port, "socks5h"
    if _probe_http(port, timeout):
        return port, "http"
    return port, ""


def detect_local_proxy(ports: Iterable[int] | None = None, *, timeout: float = _PROBE_TIMEOUT) -> str:
    """Найти рабочий локальный прокси. Возвращает URL или пустую строку."""
    raw_ports = list(DEFAULT_PORTS if ports is None else ports)
    unique: list[int] = []
    for p in raw_ports:
        try:
            port = int(p)
        except (TypeError, ValueError):
            continue
        if 1 <= port <= 65535 and port not in unique:
            unique.append(port)
    if not unique:
        return ""
    # Проверяем все порты параллельно, чтобы поиск занимал не больше пары секунд.
    found: dict[int, str] = {}
    workers = max(1, min(8, len(unique)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix="sonora-proxy") as pool:
        try:
            for port, scheme in pool.map(lambda p: _probe_port(p, timeout), unique):
                found[port] = scheme
        except Exception:  # noqa: BLE001
            pass
    # Приоритет — порядку в списке портов (сначала самые популярные клиенты).
    for port in unique:
        scheme = found.get(port)
        if scheme:
            return f"{scheme}://{_LOCAL_HOST}:{port}"
    return ""


def detect_local_proxy_cached(*, force: bool = False) -> str:
    """То же, что detect_local_proxy, но с коротким кэшем, чтобы не сканировать
    порты перед каждой загрузкой или поиском."""
    with _cache_lock:
        now = time.monotonic()
        if not force and _cache["valid"]:
            ttl = _FOUND_TTL if _cache["url"] else _NONE_TTL
            if now - float(_cache["at"]) < ttl:
                return str(_cache["url"] or "")
        url = detect_local_proxy()
        _cache.update(valid=True, url=url, at=time.monotonic())
        return url


def invalidate_auto_proxy() -> None:
    """Сбросить кэш — следующий запрос снова поищет локальный прокси."""
    with _cache_lock:
        _cache["valid"] = False
        _cache["at"] = 0.0


def effective_proxy(cfg: Any, *, force: bool = False) -> str:
    """Прокси для сетевых запросов: ручной важнее, затем автоподхват."""
    manual = ""
    auto = True
    try:
        manual = str(cfg.get("network", "proxy_url", default="") or "").strip()
        auto = bool(cfg.get("network", "auto_proxy", default=True))
    except Exception:  # noqa: BLE001
        pass
    if manual:
        return manual
    if not auto:
        return ""
    return detect_local_proxy_cached(force=force)
