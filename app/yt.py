"""Поиск на YouTube и фоновая загрузка аудио через yt-dlp с жёстким ratelimit."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import heapq
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse, urlsplit, urlunsplit

import requests
import yt_dlp

from . import art
from .config import AUDIO_DIR, THUMB_DIR, TMP_DIR, audio_path, is_cached, safe_id, thumb_path

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


class DownloadCancelled(Exception):
    pass


def validate_proxy_url(url: str) -> str | None:
    """Возвращает текст ошибки или None, если прокси корректен."""
    url = (url or "").strip()
    if not url:
        return None
    try:
        parsed = urlparse(url)
    except ValueError:
        return "Некорректный адрес прокси"
    if parsed.scheme.lower() not in ("http", "https", "socks5", "socks5h"):
        return "Поддерживаются схемы http://, https://, socks5:// и socks5h://"
    if not parsed.hostname:
        return "В адресе прокси не указан хост"
    try:
        port = parsed.port
    except ValueError:
        return "Некорректный порт прокси"
    if port is None:
        return "Укажите порт, например socks5://127.0.0.1:1080"
    return None


def friendly_error(exc: BaseException, proxy: str = "") -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
    low = text.lower()
    if "proxy" in low or isinstance(exc, requests.exceptions.ProxyError):
        return "Прокси недоступен. Проверьте адрес и порт в разделе «Мой аккаунт»."
    if any(k in low for k in ("timed out", "timeout", "connection", "getaddrinfo", "network", "unreachable", "temporary failure")):
        suffix = " Проверьте прокси в разделе «Мой аккаунт»." if proxy else " Проверьте подключение к интернету."
        return "Не удалось подключиться к YouTube." + suffix
    if "sign in" in low or "bot" in low:
        return "YouTube запросил подтверждение. Попробуйте другой PROXY_URL или повторите позже."
    if "unsupported url" in low:
        return "Некорректная ссылка YouTube."
    if "video unavailable" in low or "private video" in low:
        return "Видео недоступно для загрузки."
    if "requested format is not available" in low:
        return "Для этого видео нет доступной аудиодорожки."
    text = re.sub(r"^ERROR:\s*", "", text)
    text = text.splitlines()[-1] if text else ""
    return (text[:200] + "…") if len(text) > 200 else (text or "Неизвестная ошибка")


def _proxies(proxy: str) -> dict[str, str] | None:
    return {"http": proxy, "https": proxy} if proxy else None


def _effective_proxy(config) -> str:
    """Ручной прокси из настроек или автоподхват локального прокси."""
    method = getattr(config, "effective_proxy", None)
    if callable(method):
        try:
            return str(method() or "").strip()
        except Exception:  # noqa: BLE001
            pass
    try:
        return str(config.get("network", "proxy_url", default="") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _download_thumb(track_id: str, remote_url: str, proxy: str, session: requests.Session | None = None) -> str:
    """Скачивает и кэширует превью 480x270. Возвращает путь или пустую строку."""
    tid = safe_id(track_id)
    target = thumb_path(tid)
    if target.is_file() and target.stat().st_size > 1000:
        return str(target)

    candidates: list[str] = []

    def add(url: str) -> None:
        url = str(url or "").strip()
        if not url:
            return
        if url.startswith("//"):
            url = "https:" + url
        # upgrade http->https for known hosts
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        if url not in candidates:
            candidates.append(url)

    # Prefer reliable YouTube thumbnail endpoints (several hosts/formats).
    # On some networks i.ytimg.com times out, so try img.youtube.com mirrors first.
    # Covers variants requested/common: mqdefault, hqdefault, sddefault, maxresdefault, /0.jpg.
    add(f"https://img.youtube.com/vi/{tid}/hqdefault.jpg")
    add(f"https://img.youtube.com/vi/{tid}/mqdefault.jpg")
    add(f"https://img.youtube.com/vi/{tid}/sddefault.jpg")
    add(f"https://img.youtube.com/vi/{tid}/maxresdefault.jpg")
    add(f"https://img.youtube.com/vi/{tid}/0.jpg")
    add(f"https://i.ytimg.com/vi/{tid}/hqdefault.jpg")
    add(f"https://i.ytimg.com/vi/{tid}/mqdefault.jpg")
    add(f"https://i.ytimg.com/vi/{tid}/sddefault.jpg")
    add(f"https://i.ytimg.com/vi/{tid}/0.jpg")
    add(f"https://i1.ytimg.com/vi/{tid}/hqdefault.jpg")
    add(f"https://i2.ytimg.com/vi/{tid}/hqdefault.jpg")
    add(f"https://i3.ytimg.com/vi/{tid}/hqdefault.jpg")
    add(f"https://ytimg.googleusercontent.com/vi/{tid}/hqdefault.jpg")
    add(f"https://ytimg.googleusercontent.com/vi/{tid}/mqdefault.jpg")

    # Try to map remote ytimg URL to mirror hosts too.
    if remote_url:
        add(remote_url)
        try:
            parts = urlsplit(remote_url)
            host = (parts.netloc or "").lower()
            if host.endswith("ytimg.com") or host.endswith("youtube.com") or host.endswith("googleusercontent.com"):
                path = parts.path or ""
                for h in ("i.ytimg.com", "img.youtube.com", "i3.ytimg.com", "ytimg.googleusercontent.com"):
                    add(urlunsplit(("https", h, path, "", "")))
        except Exception:
            pass

    sess = session or requests.Session()
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://www.youtube.com/",
        "Connection": "keep-alive",
    }
    proxies = _proxies(proxy)
    try:
        for url in candidates:
            try:
                resp = sess.get(url, headers=headers, proxies=proxies, timeout=(8, 15), allow_redirects=True)
                if resp.status_code != 200:
                    continue
                content = resp.content or b""
                # some endpoints return tiny placeholder images; skip too-small
                if len(content) < 1200:
                    continue
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if ctype and ("image" not in ctype and "octet-stream" not in ctype):
                    continue
                img = art.make_thumb_from_bytes(content, 480, 270)
                THUMB_DIR.mkdir(parents=True, exist_ok=True)
                tmp = target.with_suffix(".tmp")
                # JPEG doesn't support alpha
                if img.mode != "RGB":
                    img = img.convert("RGB")
                img.save(tmp, "JPEG", quality=88, optimize=True)
                os.replace(tmp, target)
                return str(target)
            except Exception:
                continue
    finally:
        if session is None:
            sess.close()
    return ""


def _normalize_entries(entries: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        vid = str(entry.get("id") or entry.get("videoId") or entry.get("url") or "").strip()
        # sometimes url is full watch url
        m = re.search(r"(?:v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{6,})", vid)
        if m:
            vid = m.group(1)
        if not vid or len(vid) > 64 or vid in seen:
            continue
        if entry.get("live_status") in ("is_live", "is_upcoming") or entry.get("isLive"):
            continue
        duration = entry.get("duration")
        if duration is None:
            duration = entry.get("lengthSeconds") or entry.get("length") or 0
        try:
            duration = max(0, int(float(duration))) if duration is not None else 0
        except (TypeError, ValueError):
            duration = 0
        title = str(entry.get("title") or "Без названия").strip() or "Без названия"
        uploader = str(entry.get("uploader") or entry.get("channel") or entry.get("uploaderName") or entry.get("author") or "YouTube").strip() or "YouTube"
        thumb = ""
        thumbs = entry.get("thumbnails") or entry.get("videoThumbnails") or []
        if isinstance(thumbs, list) and thumbs:
            # prefer medium/last
            for t in reversed(thumbs):
                if isinstance(t, dict) and t.get("url"):
                    thumb = str(t["url"])
                    break
        if not thumb:
            thumb = str(entry.get("thumbnail") or entry.get("thumb") or "")
        if not thumb:
            thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        # normalize protocol-relative
        if thumb.startswith("//"):
            thumb = "https:" + thumb
        url = str(entry.get("url") or entry.get("webpage_url") or "")
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={vid}"
        seen.add(vid)
        results.append({
            "id": vid,
            "title": title,
            "uploader": uploader,
            "duration": duration,
            "url": url,
            "thumbnail": thumb,
        })
        if len(results) >= limit:
            break
    return results


def _search_via_ytdlp(query: str, proxy: str, limit: int) -> list[dict[str, Any]]:
    errors: list[str] = []
    base_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
        "retries": 2,
        "extractor_retries": 2,
        "http_headers": {"User-Agent": USER_AGENT, "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"},
    }
    if proxy:
        base_opts["proxy"] = proxy

    client_configs = [
        {"extractor_args": {"youtube": {"player_client": ["android"]}}},
        {"extractor_args": {"youtube": {"player_client": ["web"]}}},
        {"extractor_args": {"youtube": {"player_client": ["ios"]}}},
        {},  # default
    ]
    for extra in client_configs:
        opts = dict(base_opts)
        # merge extractor_args
        if "extractor_args" in extra:
            opts["extractor_args"] = extra["extractor_args"]
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"ytsearch{max(limit, 10)}:{query}", download=False)
            entries = list((info or {}).get("entries") or [])
            results = _normalize_entries(entries, limit=limit)
            if results:
                return results
        except Exception as e:
            errors.append(str(e))
            continue
    if errors:
        raise RuntimeError(errors[-1])
    return []


def _search_via_youtube_web(query: str, proxy: str, limit: int) -> list[dict[str, Any]]:
    """Fallback: scrape YouTube search page and parse ytInitialData."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    url = "https://www.youtube.com/results"
    resp = requests.get(url, params={"search_query": query, "hl": "ru", "gl": "RU"}, headers=headers,
                        proxies=_proxies(proxy), timeout=20)
    resp.raise_for_status()
    html = resp.text
    # extract ytInitialData JSON
    m = re.search(r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>", html, re.DOTALL)
    if not m:
        m = re.search(r"ytInitialData\s*=\s*(\{.*?\});", html, re.DOTALL)
    if not m:
        raise RuntimeError("Не удалось разобрать страницу YouTube")
    import json
    data = json.loads(m.group(1))

    def walk(obj):
        if isinstance(obj, dict):
            yield obj
            for v in obj.values():
                yield from walk(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from walk(v)

    entries: list[dict[str, Any]] = []
    for d in walk(data):
        vr = d.get("videoRenderer")
        if not isinstance(vr, dict):
            continue
        vid = str(vr.get("videoId") or "").strip()
        if not vid:
            continue
        title_runs = (((vr.get("title") or {}).get("runs")) or [])
        title = "".join(str(r.get("text") or "") for r in title_runs if isinstance(r, dict)).strip()
        owner_runs = (((vr.get("ownerText") or {}).get("runs")) or [])
        uploader = "".join(str(r.get("text") or "") for r in owner_runs if isinstance(r, dict)).strip()
        # duration
        dur_text = ""
        length = vr.get("lengthText") or {}
        if isinstance(length, dict):
            dur_text = str(length.get("simpleText") or "")
        duration = _parse_duration_text(dur_text)
        thumbs = ((vr.get("thumbnail") or {}).get("thumbnails")) or []
        thumb = ""
        if thumbs and isinstance(thumbs[-1], dict):
            thumb = str(thumbs[-1].get("url") or "")
        entries.append({
            "id": vid,
            "title": title or "Без названия",
            "uploader": uploader or "YouTube",
            "duration": duration,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "thumbnail": thumb or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        })
        if len(entries) >= limit:
            break
    results = _normalize_entries(entries, limit=limit)
    if not results:
        raise RuntimeError("YouTube web search не дал результатов")
    return results


def _parse_duration_text(text: str) -> int:
    t = str(text or "").strip()
    if not t:
        return 0
    parts = t.split(":")
    try:
        parts = [int(p) for p in parts]
    except Exception:
        return 0
    if len(parts) == 3:
        return parts[0]*3600 + parts[1]*60 + parts[2]
    if len(parts) == 2:
        return parts[0]*60 + parts[1]
    if len(parts) == 1:
        return parts[0]
    return 0


def _search_via_piped(query: str, proxy: str, limit: int) -> list[dict[str, Any]]:
    """Fallback: public Piped instances."""
    instances = [
        "https://pipedapi.kavin.rocks",
        "https://piped-api.lunar.icu",
        "https://api.piped.private.coffee",
        "https://pipedapi.adminforge.de",
    ]
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    last_err = None
    for base in instances:
        try:
            resp = requests.get(f"{base}/search", params={"q": query, "filter": "videos"}, headers=headers,
                                proxies=_proxies(proxy), timeout=15)
            resp.raise_for_status()
            data = resp.json()
            items = data.get("items") if isinstance(data, dict) else data
            if not isinstance(items, list):
                continue
            entries = []
            for it in items:
                if not isinstance(it, dict):
                    continue
                # piped returns url like /watch?v=...
                vid = str(it.get("url") or "")
                m = re.search(r"v=([A-Za-z0-9_-]{6,})", vid)
                if not m:
                    continue
                vid = m.group(1)
                entries.append({
                    "id": vid,
                    "title": it.get("title") or "Без названия",
                    "uploader": it.get("uploaderName") or it.get("uploader") or "YouTube",
                    "duration": it.get("duration") or 0,
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "thumbnail": it.get("thumbnail") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                })
            results = _normalize_entries(entries, limit=limit)
            if results:
                return results
        except Exception as e:
            last_err = e
            continue
    if last_err:
        raise last_err
    return []


def _search_via_invidious(query: str, proxy: str, limit: int) -> list[dict[str, Any]]:
    """Fallback: public Invidious instances."""
    instances = [
        "https://inv.nadeko.net",
        "https://invidious.nerdvpn.de",
        "https://yewtu.be",
    ]
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    last_err = None
    for base in instances:
        try:
            resp = requests.get(f"{base}/api/v1/search", params={"q": query, "type": "video"}, headers=headers,
                                proxies=_proxies(proxy), timeout=15)
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, list):
                continue
            entries = []
            for it in data:
                if not isinstance(it, dict):
                    continue
                vid = str(it.get("videoId") or "")
                if not vid:
                    continue
                entries.append({
                    "id": vid,
                    "title": it.get("title") or "Без названия",
                    "uploader": it.get("author") or "YouTube",
                    "duration": it.get("lengthSeconds") or 0,
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "thumbnail": (it.get("videoThumbnails") or [{}])[-1].get("url") if it.get("videoThumbnails") else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                })
            results = _normalize_entries(entries, limit=limit)
            if results:
                return results
        except Exception as e:
            last_err = e
            continue
    if last_err:
        raise last_err
    return []


def search_youtube(query: str, proxy_url: str = "", limit: int = 10) -> list[dict[str, Any]]:
    """Search YouTube with fallbacks. Returns up to `limit` results."""
    query = " ".join(str(query or "").split())
    if not query:
        raise ValueError("Пустой поисковый запрос")
    proxy = (proxy_url or "").strip()
    limit = max(1, min(20, int(limit or 10)))

    errors: list[str] = []
    # 1) yt-dlp (android/web/ios/default)
    try:
        results = _search_via_ytdlp(query, proxy, limit)
        if results:
            return results[:limit]
    except Exception as e:
        errors.append(f"yt-dlp: {e}")

    # 2) direct YouTube web page parsing
    try:
        results = _search_via_youtube_web(query, proxy, limit)
        if results:
            return results[:limit]
    except Exception as e:
        errors.append(f"web: {e}")

    # 3) Piped API mirrors
    try:
        results = _search_via_piped(query, proxy, limit)
        if results:
            return results[:limit]
    except Exception as e:
        errors.append(f"piped: {e}")

    # 4) Invidious API mirrors
    try:
        results = _search_via_invidious(query, proxy, limit)
        if results:
            return results[:limit]
    except Exception as e:
        errors.append(f"invidious: {e}")

    # nothing worked
    detail = " | ".join(errors)[-400:] if errors else "нет результатов"
    raise RuntimeError(f"Не удалось выполнить поиск. {detail}")

def _ffmpeg_path() -> str | None:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:  # noqa: BLE001
        pass
    return shutil.which("ffmpeg")


PREVIEW_SECONDS = 30


def preview_mp3_path(track_id: str) -> Path:
    return TMP_DIR / f"preview_{safe_id(track_id)}.mp3"


def cleanup_preview_files(keep: Path | None = None) -> None:
    """Удалить временные файлы предпросмотра (кроме keep)."""
    try:
        files = list(TMP_DIR.glob("preview_*"))
    except Exception:
        return
    for p in files:
        try:
            if keep is not None and p.resolve() == keep.resolve():
                continue
            p.unlink()
        except Exception:
            pass


def fetch_preview_audio(track: dict[str, Any], proxy: str, request_tag: str = "",
                        cancel: threading.Event | None = None) -> Path:
    """Скачать только первые PREVIEW_SECONDS секунд трека во временный MP3."""
    tid = str(track.get("id") or "").strip()
    if not tid:
        raise RuntimeError("Не указан трек для предпросмотра")
    ffmpeg = _ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError("FFmpeg не найден. Переустановите зависимости: pip install -r requirements.txt")
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    sid = safe_id(tid)
    tag = re.sub(r"[^0-9A-Za-z_\-]", "", str(request_tag or ""))[:24] or "tmp"
    prefix = f"preview_{sid}_{tag}"
    outtmpl = str(TMP_DIR / f"{prefix}.%(ext)s")

    def want_ranges(info: dict[str, Any], ydl: Any) -> list[dict[str, Any]]:
        try:
            total = float(info.get("duration") or 0)
        except (TypeError, ValueError):
            total = 0.0
        end = float(PREVIEW_SECONDS)
        if total > 0:
            end = min(end, total)
        if end <= 0.5:
            end = float(PREVIEW_SECONDS)
        return [{"start_time": 0.0, "end_time": end}]

    def hook(d: dict[str, Any]) -> None:
        if cancel is not None and cancel.is_set():
            raise DownloadCancelled()

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": outtmpl,
        "download_ranges": want_ranges,
        "force_keyframes_at_cuts": False,
        "progress_hooks": [hook],
        "retries": 2,
        "fragment_retries": 2,
        "socket_timeout": 20,
        "ffmpeg_location": ffmpeg,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "128",
        }],
    }
    if proxy:
        opts["proxy"] = proxy
    url = str(track.get("url") or "")
    if not url.startswith("http"):
        url = f"https://www.youtube.com/watch?v={tid}"
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)
        if cancel is not None and cancel.is_set():
            raise DownloadCancelled()
        produced = TMP_DIR / f"{prefix}.mp3"
        if not produced.is_file() or produced.stat().st_size <= 1024:
            candidates = [p for p in TMP_DIR.glob(f"{prefix}.*")
                          if p.suffix.lower() == ".mp3" and p.stat().st_size > 1024]
            if not candidates:
                raise RuntimeError("Не удалось получить фрагмент для предпросмотра")
            produced = candidates[0]
        return produced
    finally:
        if cancel is not None and cancel.is_set():
            for p in TMP_DIR.glob(f"{prefix}.*"):
                try:
                    p.unlink()
                except Exception:
                    pass


class PreviewManager:
    """Фоновое скачивание 30-секундных фрагментов для предпрослушивания."""

    def __init__(self, config_manager, emit: Callable[[str, str, dict[str, Any]], None]):
        self._config = config_manager
        self._emit = emit
        self._lock = threading.RLock()
        self._active_id: int | None = None
        self._cancel: threading.Event | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self, track: dict[str, Any], request_id: int) -> bool:
        tid = str(track.get("id") or "").strip()
        if not tid or self._stop.is_set():
            return False
        self.cancel()
        target = preview_mp3_path(tid)
        # старые фрагменты других треков больше не нужны
        cleanup_preview_files(keep=target)
        with self._lock:
            self._active_id = int(request_id)
            cancel = threading.Event()
            self._cancel = cancel
        if target.is_file():
            try:
                if target.stat().st_size > 4096:
                    self._emit("preview", tid, {"state": "ready", "path": str(target),
                                                "request_id": int(request_id)})
                    return True
            except OSError:
                pass
        thread = threading.Thread(target=self._run, args=(dict(track), int(request_id), cancel),
                                  name=f"sonora-preview-{tid}", daemon=True)
        with self._lock:
            self._thread = thread
        thread.start()
        return True

    def cancel(self) -> None:
        with self._lock:
            self._active_id = None
            ev = self._cancel
            self._cancel = None
            if ev is not None:
                ev.set()

    def shutdown(self) -> None:
        self._stop.set()
        self.cancel()
        thread = self._thread
        if thread is not None and thread.is_alive():
            try:
                thread.join(timeout=0.5)
            except Exception:
                pass
        cleanup_preview_files()

    def _is_active(self, request_id: int) -> bool:
        with self._lock:
            return self._active_id == int(request_id) and not self._stop.is_set()

    def _run(self, track: dict[str, Any], request_id: int, cancel: threading.Event) -> None:
        tid = str(track.get("id") or "")
        proxy = ""
        produced: Path | None = None
        try:
            if cancel.is_set() or not self._is_active(request_id):
                return
            proxy = _effective_proxy(self._config)
            produced = fetch_preview_audio(track, proxy, request_tag=f"r{request_id}", cancel=cancel)
            if cancel.is_set() or not self._is_active(request_id):
                try:
                    produced.unlink()
                except Exception:
                    pass
                return
            target = preview_mp3_path(tid)
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(produced, target)
            except Exception:
                # на Windows файл мог остаться заблокирован — играем прямо из временного
                target = produced
            self._emit("preview", tid, {"state": "ready", "path": str(target),
                                        "request_id": int(request_id)})
        except Exception as exc:  # noqa: BLE001
            if cancel.is_set() or not self._is_active(request_id):
                return
            if isinstance(exc, DownloadCancelled):
                return
            msg = friendly_error(exc, proxy)
            self._emit("preview", tid, {"state": "error", "error": msg, "request_id": int(request_id)})
        finally:
            sid = safe_id(tid)
            for p in TMP_DIR.glob(f"preview_{sid}_r{request_id}.*"):
                try:
                    p.unlink()
                except Exception:
                    pass


class DownloadManager:
    """Очередь загрузок: один фоновый воркер, приоритет у трека, который пользователь просит сыграть."""

    def __init__(self, config_manager, emit: Callable[[str, str, dict[str, Any]], None]):
        self._config = config_manager
        self._emit = emit  # потокобезопасный callback: (event, track_id, payload)
        self._lock = threading.RLock()
        self._heap: list[tuple[int, int, dict[str, Any], int, threading.Event]] = []
        self._jobs: dict[str, dict[str, Any]] = {}
        self._tokens: dict[str, int] = {}
        self._cancels: dict[str, threading.Event] = {}
        self._seq = 0
        self._token_seq = 0
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sonora-downloader", daemon=True)
        self._thread.start()

    # ---- публичное API ----
    def status(self, track_id: str) -> dict[str, Any] | None:
        with self._lock:
            st = self._jobs.get(track_id)
            return dict(st) if st else None

    def enqueue(self, track: dict[str, Any], priority: int = 1) -> bool:
        tid = str(track.get("id") or "")
        if not tid:
            return False
        with self._lock:
            if is_cached(tid):
                if not self._jobs.get(tid) or self._jobs[tid].get("state") != "done":
                    self._set_locked(tid, "done", 100.0)
                return False
            current = self._jobs.get(tid)
            if current and current.get("state") in ("queued", "downloading", "processing"):
                return False
            self._token_seq += 1
            token = self._token_seq
            self._tokens[tid] = token
            cancel = threading.Event()
            self._cancels[tid] = cancel
            self._seq += 1
            self._set_locked(tid, "queued", 0.0)
            heapq.heappush(self._heap, (int(priority), self._seq, dict(track), token, cancel))
        self._wake.set()
        return True

    def cancel(self, track_id: str) -> None:
        with self._lock:
            cancel = self._cancels.get(track_id)
            if cancel:
                cancel.set()
            self._tokens.pop(track_id, None)
            st = self._jobs.get(track_id)
            if st and st.get("state") in ("queued", "downloading", "processing"):
                self._set_locked(track_id, "cancelled", st.get("progress", 0.0))
        self._wake.set()

    def shutdown(self) -> None:
        self._stop.set()
        with self._lock:
            for ev in self._cancels.values():
                ev.set()
            self._tokens.clear()
        self._wake.set()
        self._thread.join(timeout=1.5)

    # ---- внутреннее ----
    def _set_locked(self, track_id: str, state: str, progress: float = 0.0, error: str = "", speed_kbps: float = 0.0) -> None:
        st = {"state": state, "progress": round(float(progress), 1), "error": error, "speed_kbps": round(float(speed_kbps), 1)}
        self._jobs[track_id] = st
        try:
            self._emit("download", track_id, dict(st))
        except Exception:  # noqa: BLE001
            pass

    def _publish(self, track_id: str, state: str, progress: float = 0.0, error: str = "", speed_kbps: float = 0.0) -> None:
        with self._lock:
            self._set_locked(track_id, state, progress, error, speed_kbps)

    def _is_current(self, track_id: str, token: int) -> bool:
        with self._lock:
            return self._tokens.get(track_id) == token

    def _run(self) -> None:
        while not self._stop.is_set():
            job = None
            with self._lock:
                while self._heap:
                    priority, _seq, track, token, cancel = heapq.heappop(self._heap)
                    if cancel.is_set() or self._tokens.get(track["id"]) != token:
                        continue
                    job = (track, token, cancel)
                    break
            if job is None:
                self._wake.wait(timeout=0.4)
                self._wake.clear()
                continue
            track, token, cancel = job
            try:
                self._process(track, token, cancel)
            except Exception as exc:  # noqa: BLE001
                if cancel.is_set():
                    self._finish_cancelled(track["id"])
                else:
                    self._publish(track["id"], "error", 0.0, friendly_error(exc, _effective_proxy(self._config)))
            finally:
                self._cleanup_temp(track["id"])

    def _finish_cancelled(self, track_id: str) -> None:
        with self._lock:
            st = self._jobs.get(track_id)
            if self._tokens.get(track_id) is None or (st and st.get("state") == "cancelled"):
                self._jobs[track_id] = {"state": "cancelled", "progress": 0.0, "error": "", "speed_kbps": 0.0}

    def _cleanup_temp(self, track_id: str) -> None:
        sid = safe_id(track_id)
        for p in TMP_DIR.glob(f"{sid}.*"):
            try:
                p.unlink()
            except OSError:
                pass

    def _process(self, track: dict[str, Any], token: int, cancel: threading.Event) -> None:
        tid = str(track["id"])
        if cancel.is_set() or not self._is_current(tid, token):
            self._finish_cancelled(tid)
            return
        if is_cached(tid):
            self._publish(tid, "done", 100.0)
            return
        snapshot = self._config.snapshot()
        net = snapshot.get("network", {})
        proxy = _effective_proxy(self._config)
        limit_kbps = max(32, min(1024, int(net.get("download_limit_kbps") or 150)))
        sid = safe_id(tid)
        ffmpeg = _ffmpeg_path()
        if not ffmpeg:
            raise RuntimeError("FFmpeg не найден. Переустановите зависимости: pip install -r requirements.txt")

        state = {"last_emit": 0.0, "last_pct": -10.0, "mode": "downloading"}

        def hook(d: dict[str, Any]) -> None:
            if cancel.is_set():
                raise DownloadCancelled()
            status = d.get("status")
            now = time.monotonic()
            if status == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes") or 0
                pct = (done / total * 100.0) if total else 0.0
                pct = max(0.0, min(97.0, pct))
                speed = float(d.get("speed") or 0.0) / 1024.0
                if state["mode"] != "downloading" or pct - state["last_pct"] >= 0.8 or now - state["last_emit"] >= 0.35:
                    state.update(last_emit=now, last_pct=pct, mode="downloading")
                    self._publish(tid, "downloading", pct, speed_kbps=speed)
            elif status == "finished":
                state.update(last_emit=now, mode="processing")
                self._publish(tid, "processing", 98.0)

        def pp_hook(d: dict[str, Any]) -> None:
            if cancel.is_set():
                raise DownloadCancelled()
            if d.get("status") in ("started", "processing"):
                state["mode"] = "processing"
                self._publish(tid, "processing", 98.0)

        outtmpl = str(TMP_DIR / f"{sid}.%(ext)s")
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": outtmpl,
            "ratelimit": limit_kbps * 1024,  # жёсткий предел: yt-dlp спит после каждого блока 1 КБ
            "concurrent_fragment_downloads": 1,
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 20,
            "ffmpeg_location": ffmpeg,
            "progress_hooks": [hook],
            "postprocessor_hooks": [pp_hook],
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        }
        if proxy:
            opts["proxy"] = proxy
        url = str(track.get("url") or "")
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={tid}"

        self._publish(tid, "downloading", 0.0)
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)

        if cancel.is_set() or not self._is_current(tid, token):
            self._finish_cancelled(tid)
            return
        produced = TMP_DIR / f"{sid}.mp3"
        if not produced.is_file():
            candidates = [p for p in TMP_DIR.glob(f"{sid}.*") if p.suffix.lower() == ".mp3" and p.stat().st_size > 1024]
            if not candidates:
                raise RuntimeError("Не удалось получить MP3-файл после конвертации")
            produced = candidates[0]
        AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        target = audio_path(tid)
        if cancel.is_set() or not self._is_current(tid, token):
            self._finish_cancelled(tid)
            return
        os.replace(produced, target)
        if cancel.is_set() or not self._is_current(tid, token):
            # трек удалили из библиотеки в последний момент — не оставляем осиротевший файл в кэше
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            self._finish_cancelled(tid)
            return
        self._publish(tid, "done", 100.0)
        # Обложку догружаем уже после сигнала о готовности, чтобы не задерживать автозапуск
        if not thumb_path(tid).is_file():
            owner = self

            def fetch_cover() -> None:
                try:
                    path = _download_thumb(tid, str(track.get("thumbnail") or ""), proxy)
                    if path and not owner._stop.is_set():
                        owner._emit("cover", tid, {})
                except Exception:  # noqa: BLE001
                    pass

            threading.Thread(target=fetch_cover, name="sonora-cover", daemon=True).start()
