"""Persistent short-lived input state and report cache for the Telegram book flow."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path


class ReadingReportState:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.state_file = directory / "reading_report_state.json"
        self.cache_file = directory / "reading_report_cache.json"

    @staticmethod
    def _read(path: Path) -> dict:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _write(path: Path, value: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, path)

    def set_pending(self, chat_id: int, title: str = "", mode: str = "") -> None:
        data = self._read(self.state_file)
        data[str(chat_id)] = {"title": title, "mode": mode, "expires": time.time() + 600}
        self._write(self.state_file, data)

    def get_pending(self, chat_id: int) -> dict | None:
        data = self._read(self.state_file)
        item = data.get(str(chat_id))
        if not item or item.get("expires", 0) < time.time():
            if str(chat_id) in data:
                data.pop(str(chat_id), None)
                self._write(self.state_file, data)
            return None
        return item

    def clear_pending(self, chat_id: int) -> None:
        data = self._read(self.state_file)
        if data.pop(str(chat_id), None) is not None:
            self._write(self.state_file, data)

    @staticmethod
    def cache_key(title: str, mode: str) -> str:
        return f"{title.strip().casefold()}::{mode}"

    def get_report(self, title: str, mode: str) -> str | None:
        item = self._read(self.cache_file).get(self.cache_key(title, mode), {})
        if item.get("expires", 0) >= time.time():
            return item.get("report")
        return None

    def save_report(self, title: str, mode: str, report: str) -> None:
        data = self._read(self.cache_file)
        data[self.cache_key(title, mode)] = {"report": report, "expires": time.time() + 30 * 86400}
        self._write(self.cache_file, data)
