"""Избранные треки и пользовательские плейлисты Sonora (playlists.json)."""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from .config import PLAYLISTS_PATH

MAX_NAME = 48


def _clean_name(name: Any, fallback: str = "Новый плейлист") -> str:
    text = " ".join(str(name or "").split())
    if not text:
        text = fallback
    return text[:MAX_NAME]


def _clean_ids(values: Any) -> list[str]:
    ids: list[str] = []
    seen: set[str] = set()
    if not isinstance(values, list):
        return ids
    for item in values:
        tid = str(item or "").strip()
        if tid and tid not in seen:
            seen.add(tid)
            ids.append(tid)
    return ids


class PlaylistManager:
    def __init__(self, path: Path = PLAYLISTS_PATH) -> None:
        self.path = Path(path)
        self._favorites: list[str] = []
        self._playlists: list[dict[str, Any]] = []
        self.load()

    # ------------------------------------------------------------------ файл
    def load(self) -> None:
        data: dict[str, Any] = {}
        if self.path.exists():
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:  # noqa: BLE001
                data = {}
        if not isinstance(data, dict):
            data = {}

        self._favorites = _clean_ids(data.get("favorites"))

        playlists: list[dict[str, Any]] = []
        seen_pl: set[str] = set()
        raw_playlists = data.get("playlists")
        if isinstance(raw_playlists, list):
            for raw in raw_playlists:
                if not isinstance(raw, dict):
                    continue
                pid = str(raw.get("id") or "").strip()
                if not pid or pid in seen_pl:
                    continue
                seen_pl.add(pid)
                try:
                    created = float(raw.get("created_at") or time.time())
                except (TypeError, ValueError):
                    created = time.time()
                playlists.append({
                    "id": pid,
                    "name": _clean_name(raw.get("name")),
                    "track_ids": _clean_ids(raw.get("track_ids")),
                    "created_at": created,
                })
        self._playlists = playlists

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        payload = {
            "version": 1,
            "favorites": self._favorites,
            "playlists": self._playlists,
        }
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    # ------------------------------------------------------------- избранное
    def is_favorite(self, track_id: str) -> bool:
        return str(track_id) in self._favorites

    def favorites(self) -> list[str]:
        return list(self._favorites)

    def toggle_favorite(self, track_id: str) -> bool:
        tid = str(track_id)
        if tid in self._favorites:
            self._favorites.remove(tid)
            state = False
        else:
            self._favorites.insert(0, tid)
            state = True
        self.save()
        return state

    def add_favorite(self, track_id: str) -> bool:
        tid = str(track_id)
        if tid in self._favorites:
            return False
        self._favorites.insert(0, tid)
        self.save()
        return True

    # -------------------------------------------------------------- плейлисты
    def playlists(self) -> list[dict[str, Any]]:
        return [
            {"id": p["id"], "name": p["name"], "track_ids": list(p["track_ids"]), "created_at": p["created_at"]}
            for p in self._playlists
        ]

    def get(self, playlist_id: str) -> dict[str, Any] | None:
        pid = str(playlist_id)
        for p in self._playlists:
            if p["id"] == pid:
                return p
        return None

    def create(self, name: str) -> dict[str, Any]:
        base = _clean_name(name)
        existing = {p["name"].casefold() for p in self._playlists}
        final = base
        counter = 2
        while final.casefold() in existing:
            suffix = f" ({counter})"
            final = base[: MAX_NAME - len(suffix)] + suffix
            counter += 1
        item = {
            "id": f"pl_{uuid.uuid4().hex[:10]}",
            "name": final,
            "track_ids": [],
            "created_at": time.time(),
        }
        self._playlists.append(item)
        self.save()
        return {"id": item["id"], "name": item["name"], "track_ids": [], "created_at": item["created_at"]}

    def rename(self, playlist_id: str, name: str) -> bool:
        p = self.get(playlist_id)
        if not p:
            return False
        new_name = _clean_name(name, p["name"])
        if new_name == p["name"]:
            return False
        p["name"] = new_name
        self.save()
        return True

    def delete(self, playlist_id: str) -> dict[str, Any] | None:
        pid = str(playlist_id)
        for i, p in enumerate(self._playlists):
            if p["id"] == pid:
                removed = self._playlists.pop(i)
                self.save()
                return removed
        return None

    def contains(self, playlist_id: str, track_id: str) -> bool:
        p = self.get(playlist_id)
        return bool(p and str(track_id) in p["track_ids"])

    def add_track(self, playlist_id: str, track_id: str) -> bool:
        p = self.get(playlist_id)
        tid = str(track_id)
        if not p or tid in p["track_ids"]:
            return False
        p["track_ids"].append(tid)
        self.save()
        return True

    def remove_track(self, playlist_id: str, track_id: str) -> bool:
        p = self.get(playlist_id)
        tid = str(track_id)
        if not p or tid not in p["track_ids"]:
            return False
        p["track_ids"].remove(tid)
        self.save()
        return True

    @staticmethod
    def _move_id(items: list[str], track_id: str, new_index: int) -> bool:
        tid = str(track_id)
        n = len(items)
        if n < 2:
            return False
        try:
            idx = items.index(tid)
            target = max(0, min(n - 1, int(new_index)))
        except (ValueError, TypeError):
            return False
        if target == idx:
            return False
        items.pop(idx)
        items.insert(target, tid)
        return True

    def move_favorite(self, track_id: str, new_index: int) -> bool:
        """Переставить трек в избранном и сохранить порядок."""
        if not self._move_id(self._favorites, track_id, new_index):
            return False
        self.save()
        return True

    def move_track(self, playlist_id: str, track_id: str, new_index: int) -> bool:
        """Переставить трек внутри плейлиста и сохранить порядок."""
        p = self.get(playlist_id)
        if not p:
            return False
        if not self._move_id(p["track_ids"], track_id, new_index):
            return False
        self.save()
        return True

    def playlists_with_track(self, track_id: str) -> list[str]:
        tid = str(track_id)
        return [p["id"] for p in self._playlists if tid in p["track_ids"]]

    def cleanup(self, valid_ids: set[str]) -> None:
        """Убрать ссылки на треки, которых больше нет в библиотеке."""
        valid = {str(i) for i in valid_ids}
        changed = False
        new_favs = [tid for tid in self._favorites if tid in valid]
        if new_favs != self._favorites:
            self._favorites = new_favs
            changed = True
        for p in self._playlists:
            new_ids = [tid for tid in p["track_ids"] if tid in valid]
            if new_ids != p["track_ids"]:
                p["track_ids"] = new_ids
                changed = True
        if changed:
            self.save()
