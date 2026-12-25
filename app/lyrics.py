"""Поиск текстов песен через LRCLIB, разбор LRC и кэширование."""
from __future__ import annotations

import concurrent.futures
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

try:
    import yaml  # type: ignore
except Exception:  # noqa: BLE001
    yaml = None

LRCLIB_SEARCH_URL = "https://lrclib.net/api/search"
LYRICS_OVH_URL = "https://api.lyrics.ovh/v1"
GENIUS_SEARCH_URL = "https://genius.com/api/search/multi"
USER_AGENT = "Sonora/1.0 (Windows music player; lyrics via LRCLIB)"
GENIUS_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}
# Версия формата кэша: 2 — строки и слова из точной расширенной синхронизации LRCLIB.
LYRICS_FORMAT_VERSION = 2

_TIME_TAG = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_META_TAG = re.compile(r"^\[(ar|ti|al|by|offset|length|re|ve):([^\]]*)\]\s*$", re.IGNORECASE)
_WORD_TAG = re.compile(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>")

# Шумные пометки в названиях роликов YouTube
_NOISE_RE = re.compile(
    r"\s*[\(\[\{]\s*(?:official\s*(?:music\s*)?(?:video|audio|clip)|"
    r"music\s*video|lyrics?|lyric\s*video|visuali[sz]er|audio|hd|hq|4k|"
    r"remaster(?:ed)?(?:\s*\d{4})?|live|sped\s*up|slowed(?:\s*\+\s*reverb)?|"
    r"nightcore|prod\.?[^)\]\}]*|clip\s*officiel|премьера|клип|лирик[а-я]*|"
    r"текст\s*песни|караоке|karaoke)[^)\]\}]*[\)\]\}]\s*",
    re.IGNORECASE,
)


def clean_title(title: str) -> str:
    t = str(title or "")
    t = _NOISE_RE.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—|")
    return t or str(title or "").strip()


def split_artist_title(title: str) -> tuple[str, str]:
    """Если в названии есть «Исполнитель - Песня», разделить на части."""
    raw = clean_title(title)
    for sep in (" - ", " – ", " — "):
        if sep in raw:
            left, right = raw.split(sep, 1)
            left, right = left.strip(), right.strip()
            if left and right:
                return left, right
    return "", raw


def parse_lrc(text: str) -> list[list[Any]]:
    """Разобрать LRC в список [время_в_секундах, строка], отсортированный по времени."""
    if not text:
        return []
    offset = 0.0
    raw_lines = str(text).splitlines()
    # Сначала ищем глобальный offset
    for line in raw_lines:
        m = _META_TAG.match(line.strip())
        if m and m.group(1).lower() == "offset":
            try:
                offset = float(m.group(2).strip()) / 1000.0
            except (TypeError, ValueError):
                offset = 0.0
            break

    out: list[tuple[float, str]] = []
    for line in raw_lines:
        s = line.strip()
        if not s:
            continue
        if _META_TAG.match(s):
            continue
        tags = list(_TIME_TAG.finditer(s))
        if not tags:
            continue
        # Текст после последнего временного тега
        lyric = s[tags[-1].end():]
        lyric = _WORD_TAG.sub("", lyric).strip()
        for tag in tags:
            mm = int(tag.group(1))
            ss = int(tag.group(2))
            frac = tag.group(3) or ""
            if frac:
                frac_val = float("0." + frac) if len(frac) <= 3 else float(frac[:3]) / 1000.0
            else:
                frac_val = 0.0
            t = mm * 60 + ss + frac_val - offset
            t = max(0.0, t)
            out.append((t, lyric))
    out.sort(key=lambda x: x[0])

    # Убираем дубли одинакового времени, сохраняя непустой текст
    merged: list[tuple[float, str]] = []
    for t, lyric in out:
        if merged and abs(merged[-1][0] - t) < 0.02:
            if not merged[-1][1] and lyric:
                merged[-1] = (t, lyric)
        else:
            merged.append((t, lyric))
    return [[round(t, 3), lyric] for t, lyric in merged]


def _proxy_dict(proxy_url: str) -> dict[str, str] | None:
    p = str(proxy_url or "").strip()
    return {"http": p, "https": p} if p else None


def _score_candidate(item: dict[str, Any], duration: float, want_synced: bool = True) -> tuple:
    synced = bool(str(item.get("syncedLyrics") or "").strip())
    plain = bool(str(item.get("plainLyrics") or "").strip())
    instrumental = bool(item.get("instrumental"))
    try:
        item_dur = float(item.get("duration") or 0)
    except (TypeError, ValueError):
        item_dur = 0.0
    diff = abs(item_dur - duration) if (duration > 0 and item_dur > 0) else 99.0
    lyricsfile = str(item.get("lyricsfile") or "")
    has_rich = bool(lyricsfile.strip()) and "lines:" in lyricsfile and "start_ms:" in lyricsfile
    has_word_sync = has_rich and "words:" in lyricsfile
    return (
        1 if synced else 0,
        1 if (plain or instrumental) else 0,
        1 if (want_synced and synced) else 0,
        1 if has_word_sync else 0,
        1 if has_rich else 0,
        -min(diff, 60.0),
    )


def _select_best(results: list[dict[str, Any]], duration: float) -> dict[str, Any] | None:
    candidates: list[dict[str, Any]] = []
    for item in results or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("syncedLyrics") or "").strip() or str(item.get("plainLyrics") or "").strip() \
                or item.get("instrumental"):
            candidates.append(item)
    if not candidates:
        return None
    candidates.sort(key=lambda it: _score_candidate(it, duration), reverse=True)
    return candidates[0]


def parse_rich_sync(raw: str) -> tuple[list[list[Any]], list[list[list[float]]]]:
    """Разобрать точную пословную синхронизацию LRCLIB (поле lyricsfile, YAML).

    Возвращает:
      - synced: [[время_строки_в_секундах, текст], ...]
      - word_sync: для каждой строки список [начало_сек, конец_сек] по словам
        (в том же порядке, что и слова, разделённые пробелами в тексте строки).
    Если поле пустое/некорректное — возвращает ([], []).
    """
    if not raw or yaml is None:
        return [], []
    try:
        data = yaml.safe_load(str(raw))
    except Exception:  # noqa: BLE001
        return [], []
    if not isinstance(data, dict):
        return [], []
    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list):
        return [], []

    parsed: list[tuple[float, int, str, list[list[float]]]] = []
    for order, ln in enumerate(raw_lines):
        if not isinstance(ln, dict):
            continue
        text = " ".join(str(ln.get("text") or "").replace("\r", " ").replace("\n", " ").split())
        if not text:
            continue
        try:
            start_ms = float(ln.get("start_ms"))
        except (TypeError, ValueError):
            continue
        if start_ms < 0:
            continue
        try:
            end_ms = float(ln.get("end_ms") or 0.0)
        except (TypeError, ValueError):
            end_ms = 0.0

        spans = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
        raw_words = ln.get("words")
        rich_words: list[tuple[float, str]] = []
        if isinstance(raw_words, list):
            for wd in raw_words:
                if not isinstance(wd, dict):
                    continue
                wtext = str(wd.get("text") or "").strip()
                if not wtext:
                    continue
                try:
                    wstart = float(wd.get("start_ms"))
                except (TypeError, ValueError):
                    continue
                if wstart >= 0:
                    rich_words.append((wstart, wtext))
        rich_words.sort(key=lambda x: x[0])

        token_times: dict[int, list[float]] = {}
        if rich_words and spans:
            cursor = 0
            aligned = True
            for wi, (wstart, wtext) in enumerate(rich_words):
                next_start = rich_words[wi + 1][0] if wi + 1 < len(rich_words) else 0.0
                if next_start > wstart:
                    wend_ms = next_start
                elif end_ms > wstart:
                    wend_ms = end_ms
                else:
                    wend_ms = wstart + 450.0
                pos = text.find(wtext, cursor)
                if pos < 0:
                    aligned = False
                    break
                cursor = pos + len(wtext)
                end_pos = cursor
                touched = [
                    ti for ti, (ts, te) in enumerate(spans)
                    if ts < end_pos and te > pos
                ]
                if not touched:
                    aligned = False
                    break
                for token_idx in touched:
                    if token_idx in token_times:
                        token_times[token_idx][1] = max(token_times[token_idx][1], wend_ms)
                    else:
                        token_times[token_idx] = [wstart, wend_ms]
            if aligned and len(token_times) == len(spans):
                words_out = [
                    [round(token_times[ti][0] / 1000.0, 3), round(token_times[ti][1] / 1000.0, 3)]
                    for ti in range(len(spans))
                ]
            else:
                words_out = []
        else:
            words_out = []
        parsed.append((round(start_ms / 1000.0, 3), order, text, words_out))

    parsed.sort(key=lambda x: (x[0], x[1]))
    synced = [[t, text] for t, _order, text, _words in parsed]
    word_sync = [words for _t, _order, _text, words in parsed]
    return synced, word_sync


def _normalize_result(track_id: str, item: dict[str, Any]) -> dict[str, Any]:
    synced_raw = str(item.get("syncedLyrics") or "").strip()
    plain = str(item.get("plainLyrics") or "").strip()
    rich_lines, rich_words = parse_rich_sync(str(item.get("lyricsfile") or ""))
    # Точные строки/слова из lyricsfile важнее syncedLyrics: у некоторых
    # записей LRCLIB обычный LRC сдвинут по времени относительно аудио.
    synced = rich_lines if rich_lines else (parse_lrc(synced_raw) if synced_raw else [])
    word_sync = rich_words if rich_lines else []
    instrumental = bool(item.get("instrumental"))
    if not synced and not plain and not instrumental:
        # Иногда syncedLyrics приходит без тегов — покажем как обычный текст
        if synced_raw:
            plain = synced_raw
        else:
            return {}
    return {
        "track_id": str(track_id),
        "found": True,
        "synced": synced,
        "word_sync": word_sync,
        "plain": plain,
        "instrumental": instrumental,
        "source": "LRCLIB",
        "matched_title": str(item.get("trackName") or ""),
        "matched_artist": str(item.get("artistName") or ""),
        "fetched_at": time.time(),
        "format_version": LYRICS_FORMAT_VERSION,
    }


def _search_queries(track: dict[str, Any]) -> list[dict[str, str]]:
    title = str(track.get("title") or "").strip()
    uploader = str(track.get("uploader") or "").strip()
    clean = clean_title(title)
    artist_in_title, song_in_title = split_artist_title(title)
    queries: list[dict[str, str]] = []

    def add(params: dict[str, str]) -> None:
        if not any(params.get(k) for k in ("track_name", "q")):
            return
        if params not in queries:
            queries.append(params)

    if clean and uploader:
        add({"track_name": clean, "artist_name": uploader})
    if artist_in_title and song_in_title:
        add({"track_name": song_in_title, "artist_name": artist_in_title})
        if uploader and uploader.lower() not in artist_in_title.lower():
            add({"track_name": song_in_title, "artist_name": uploader})
    if clean:
        add({"track_name": clean})
    if uploader and clean:
        add({"q": f"{uploader} {clean}"})
    return queries[:4]


def _clean_artist(value: str) -> str:
    a = re.sub(r"\s*-\s*Topic\s*$", "", str(value or ""), flags=re.IGNORECASE).strip()
    a = re.sub(r"\s*VEVO\s*$", "", a, flags=re.IGNORECASE).strip()
    return a


def _ovh_variants(track: dict[str, Any]) -> list[tuple[str, str]]:
    title = str(track.get("title") or "").strip()
    uploader = _clean_artist(str(track.get("uploader") or ""))
    clean = clean_title(title)
    artist_in_title, song_in_title = split_artist_title(title)
    variants: list[tuple[str, str]] = []

    def add(artist: str, song: str) -> None:
        artist, song = artist.strip(), song.strip()
        if artist and song and (artist, song) not in variants:
            variants.append((artist, song))

    if artist_in_title and song_in_title:
        add(artist_in_title, song_in_title)
        if uploader and uploader.lower() not in artist_in_title.lower():
            add(uploader, song_in_title)
    if uploader and clean:
        add(uploader, clean)
    if uploader and title:
        add(uploader, title)
    return variants[:4]


def _fetch_lyrics_ovh(track: dict[str, Any], proxies: dict[str, str] | None, timeout: float) -> dict[str, Any] | None:
    """Запасной источник — api.lyrics.ovh (обычный текст без синхронизации)."""
    tid = str(track.get("id") or "")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    for artist, song in _ovh_variants(track):
        url = f"{LYRICS_OVH_URL}/{quote(artist, safe='')}/{quote(song, safe='')}"
        try:
            resp = requests.get(url, headers=headers, proxies=proxies, timeout=timeout)
            if resp.status_code != 200:
                continue
            data = resp.json()
            text = str((data or {}).get("lyrics") or "").strip()
            if not text:
                continue
            return {
                "track_id": tid,
                "found": True,
                "synced": [],
                "word_sync": [],
                "plain": text,
                "instrumental": False,
                "source": "Lyrics.ovh",
                "matched_title": song,
                "matched_artist": artist,
                "fetched_at": time.time(),
                "format_version": LYRICS_FORMAT_VERSION,
            }
        except Exception:
            continue
    return None


_VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
_GENIUS_TRANSLATION_RE = re.compile(
    r"translat|перевод|çeviri|traducci|tradução|türkçe|romaji|romanized|"
    r"english|español|français|deutsch|polski|italiano",
    re.IGNORECASE,
)


class _GeniusLyricsParser(HTMLParser):
    """Вытаскивает текст из блоков data-lyrics-container="true" на странице Genius."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._stack: list[tuple[str, bool, bool]] = []
        self._lyrics_depth = 0
        self._skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _VOID_TAGS:
            if tag == "br" and self._lyrics_depth > 0 and self._skip_depth == 0:
                self.parts.append("\n")
            return
        attr = {str(k): str(v or "") for k, v in attrs}
        is_lyrics = attr.get("data-lyrics-container") == "true"
        is_excluded = attr.get("data-exclude-from-selection") == "true"
        self._stack.append((tag, is_lyrics, is_excluded))
        if is_lyrics:
            self._lyrics_depth += 1
        if is_excluded:
            self._skip_depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "br" and self._lyrics_depth > 0 and self._skip_depth == 0:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _VOID_TAGS:
            return
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                popped = self._stack[i:]
                del self._stack[i:]
                closed_lyrics = False
                for _t, is_lyrics, is_excluded in reversed(popped):
                    if is_excluded:
                        self._skip_depth = max(0, self._skip_depth - 1)
                    if is_lyrics:
                        self._lyrics_depth = max(0, self._lyrics_depth - 1)
                        closed_lyrics = True
                if closed_lyrics and self._lyrics_depth == 0:
                    self.parts.append("\n")
                break

    def handle_data(self, data: str) -> None:
        if self._lyrics_depth > 0 and self._skip_depth == 0:
            self.parts.append(data)


def _parse_genius_lyrics(html: str) -> str:
    parser = _GeniusLyricsParser()
    try:
        parser.feed(str(html or ""))
        parser.close()
    except Exception:  # noqa: BLE001
        return ""
    text = "".join(parser.parts).replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for raw in text.split("\n"):
        line = raw.strip()
        if line.lower() == "embed":
            continue
        if not line and (not lines or not lines[-1]):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _genius_hit_score(hit: dict[str, Any], artist: str, song: str) -> int:
    title = str(hit.get("title") or "")
    url = str(hit.get("url") or "")
    if not url or "/artists/" in url:
        return -100
    if _GENIUS_TRANSLATION_RE.search(title) or _GENIUS_TRANSLATION_RE.search(url):
        return -100
    tl = title.lower()
    score = 0
    sl = song.lower().strip()
    if sl and sl in tl:
        score += 3
    song_words = [w for w in re.findall(r"\w+", sl) if len(w) > 2]
    if song_words:
        score += sum(2 for w in song_words if w in tl)
    if artist and artist.lower() in tl:
        score += 2
    if url.endswith("-lyrics"):
        score += 1
    return score


def _fetch_lyrics_genius(track: dict[str, Any], proxies: dict[str, str] | None, timeout: float) -> dict[str, Any] | None:
    """Запасной источник — Genius (обычный текст без синхронизации)."""
    tid = str(track.get("id") or "")
    headers = dict(GENIUS_HEADERS)
    headers["Accept"] = "application/json"
    for artist, song in _ovh_variants(track):
        query = f"{artist} {song}".strip()
        if not query:
            continue
        try:
            resp = requests.get(
                GENIUS_SEARCH_URL, params={"q": query}, headers=headers,
                proxies=proxies, timeout=(min(4.0, timeout), min(8.0, timeout)),
            )
            if resp.status_code != 200:
                continue
            data = resp.json()
        except Exception:  # noqa: BLE001
            continue
        hits: list[dict[str, Any]] = []
        for section in (data or {}).get("response", {}).get("sections", []) or []:
            for hit in (section or {}).get("hits", []) or []:
                result = (hit or {}).get("result") or {}
                if isinstance(result, dict) and result.get("url"):
                    hits.append(result)
        ranked = sorted(
            ((_genius_hit_score(h, artist, song), h) for h in hits),
            key=lambda pair: pair[0], reverse=True,
        )
        for score, hit in ranked[:3]:
            if score <= 0:
                break
            try:
                page = requests.get(
                    str(hit["url"]), headers=GENIUS_HEADERS, proxies=proxies,
                    timeout=(min(4.0, timeout), min(10.0, timeout)),
                )
                if page.status_code != 200:
                    continue
                text = _parse_genius_lyrics(page.text)
            except Exception:  # noqa: BLE001
                continue
            if not text:
                continue
            return {
                "track_id": tid,
                "found": True,
                "synced": [],
                "word_sync": [],
                "plain": text,
                "instrumental": False,
                "source": "Genius",
                "matched_title": str(hit.get("title") or song),
                "matched_artist": artist,
                "fetched_at": time.time(),
                "format_version": LYRICS_FORMAT_VERSION,
            }
    return None


def fetch_lyrics(track: dict[str, Any], proxy_url: str = "", *, timeout: float = 12.0) -> dict[str, Any] | None:
    """Найти текст песни. Возвращает нормализованный словарь или None."""
    tid = str(track.get("id") or "")
    if not tid:
        return None
    try:
        duration = float(track.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    proxies = _proxy_dict(proxy_url)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    lrclib_timeout = (min(2.5, timeout), min(4.0, timeout))
    for params in _search_queries(track):
        try:
            resp = requests.get(
                LRCLIB_SEARCH_URL, params=params, headers=headers,
                proxies=proxies, timeout=lrclib_timeout,
            )
            if resp.status_code != 200:
                continue
            data = resp.json()
            if not isinstance(data, list):
                continue
            best = _select_best(data, duration)
            if best is not None:
                normalized = _normalize_result(tid, best)
                if normalized:
                    return normalized
        except Exception:
            # сеть недоступна/таймаут — нет смысла повторять остальные варианты запроса
            break
    # Запасные источники опрашиваем параллельно: lyrics.ovh (быстрый API) и
    # Genius (находит русские песни, которых нет в lyrics.ovh).
    fallback_timeout = min(5.0, timeout)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="sonora-lyrics-src") as pool:
        ovh_future = pool.submit(_fetch_lyrics_ovh, track, proxies, fallback_timeout)
        genius_future = pool.submit(_fetch_lyrics_genius, track, proxies, fallback_timeout)
        try:
            ovh_result = ovh_future.result()
        except Exception:  # noqa: BLE001
            ovh_result = None
        try:
            genius_result = genius_future.result()
        except Exception:  # noqa: BLE001
            genius_result = None
    if ovh_result:
        return ovh_result
    if genius_result:
        return genius_result
    return None


def lyrics_cache_path(lyrics_dir: str | Path, track_id: str) -> Path:
    from .config import safe_id
    return Path(lyrics_dir) / f"{safe_id(track_id)}.json"


def load_cached_lyrics(lyrics_dir: str | Path, track_id: str) -> dict[str, Any] | None:
    path = lyrics_cache_path(lyrics_dir, track_id)
    try:
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data.get("found"):
            return None
        return data
    except Exception:
        return None


def save_cached_lyrics(lyrics_dir: str | Path, track_id: str, data: dict[str, Any]) -> None:
    try:
        d = Path(lyrics_dir)
        d.mkdir(parents=True, exist_ok=True)
        path = lyrics_cache_path(d, track_id)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def delete_cached_lyrics(lyrics_dir: str | Path, track_id: str) -> None:
    try:
        p = lyrics_cache_path(lyrics_dir, track_id)
        if p.exists():
            p.unlink()
    except Exception:
        pass
