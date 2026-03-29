from __future__ import annotations

import json
import os


class PendingClarificationStore:
    def __init__(self, path: str):
        self.path = path
        self.data: dict[str, dict] = {}

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as file_handle:
                self.data = json.load(file_handle)
        except (FileNotFoundError, json.JSONDecodeError):
            self.data = {}

    def save(self):
        with open(self.path, "w", encoding="utf-8") as file_handle:
            json.dump(self.data, file_handle, ensure_ascii=False, indent=2)

    def get(self, key: str) -> dict | None:
        return self.data.get(key)

    def set(self, key: str, value: dict):
        self.data[key] = value
        self.save()

    def delete(self, key: str):
        if key in self.data:
            del self.data[key]
            self.save()


class ProcessedMessageStore:
    def __init__(self, path: str, max_items: int = 2000):
        self.path = path
        self.max_items = max_items
        self.ids: list[str] = []
        self.id_set: set[str] = set()
        self.inflight: set[str] = set()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as file_handle:
                data = json.load(file_handle)
            self.ids = [str(item) for item in data][-self.max_items:] if isinstance(data, list) else []
        except (FileNotFoundError, json.JSONDecodeError):
            self.ids = []
        self.id_set = set(self.ids)

    def save(self):
        with open(self.path, "w", encoding="utf-8") as file_handle:
            json.dump(self.ids[-self.max_items:], file_handle, ensure_ascii=False, indent=2)

    def reserve(self, message_id: str | None) -> bool:
        if not message_id:
            return True
        if message_id in self.id_set or message_id in self.inflight:
            return False
        self.inflight.add(message_id)
        return True

    def mark_processed(self, message_id: str | None):
        if not message_id or message_id in self.id_set:
            return
        self.inflight.discard(message_id)
        self.ids.append(message_id)
        if len(self.ids) > self.max_items:
            del self.ids[:-self.max_items]
        self.id_set = set(self.ids)
        self.save()

    def release(self, message_id: str | None):
        if message_id:
            self.inflight.discard(message_id)


BASE_DIR = os.path.dirname(__file__)
pending_store = PendingClarificationStore(os.path.join(BASE_DIR, "pending_clarifications.json"))
processed_store = ProcessedMessageStore(os.path.join(BASE_DIR, "processed_message_ids.json"))
