from __future__ import annotations

from app.storage.database import (
    claim_reserved_message,
    commit_pending_confirmation,
    delete_pending_clarification,
    delete_pending_confirmation,
    get_pending_clarification,
    get_pending_confirmation,
    mark_processed_message,
    release_processed_message,
    reserve_processed_message,
    save_event,
    set_pending_clarification,
    set_pending_confirmation,
)


class _JsonStateStore:
    def __init__(self, use_database: bool | None = None):
        # Default to True - on Lambda every cold start is a fresh process, so
        # in-memory state would be lost between invocations.  Callers that
        # intentionally want in-memory (e.g. unit tests) pass use_database=False.
        self.use_database = True if use_database is None else use_database
        self.data: dict[str, dict] = {}


class PendingClarificationStore(_JsonStateStore):
    def get(self, key: str) -> dict | None:
        if self.use_database:
            return get_pending_clarification(key)
        return self.data.get(key)

    def set(self, key: str, value: dict):
        if self.use_database:
            set_pending_clarification(key, value)
            return
        self.data[key] = value

    def delete(self, key: str):
        if self.use_database:
            delete_pending_clarification(key)
            return
        self.data.pop(key, None)


class PendingConfirmationStore(_JsonStateStore):
    def get(self, key: str) -> dict | None:
        if self.use_database:
            return get_pending_confirmation(key)
        return self.data.get(key)

    def set(self, key: str, value: dict):
        if self.use_database:
            set_pending_confirmation(key, value)
            return
        self.data[key] = value

    def delete(self, key: str):
        if self.use_database:
            delete_pending_confirmation(key)
            return
        self.data.pop(key, None)

    def commit(self, key: str, events: list[dict], *, raw_content: str, language: str | None, input_type: str) -> bool:
        """Consume the pending confirmation and save its events. False if none was pending."""
        if self.use_database:
            return commit_pending_confirmation(key, events, raw_content=raw_content, language=language, input_type=input_type)
        if self.data.pop(key, None) is None:
            return False
        for event in events:
            save_event(
                store_id=key, input_type=input_type, raw_content=raw_content, language=language,
                event_type=event["event_type"], extracted_data=event.get("extracted_data") or {},
                process_now=True, confidence=0.8,
            )
        return True


class ProcessedMessageStore:
    """WhatsApp message-id dedup. Database-backed in production; the in-memory
    mode (tests, local dev) keeps the last max_items ids in insertion order."""

    def __init__(self, max_items: int = 2000, use_database: bool | None = None):
        self.use_database = True if use_database is None else use_database
        self.max_items = max_items
        self.processed: dict[str, None] = {}
        self.inflight: set[str] = set()

    def reserve(self, message_id: str | None) -> bool:
        if not message_id:
            return True
        if message_id in self.inflight or message_id in self.processed:
            return False
        if self.use_database and not reserve_processed_message(message_id):
            return False
        self.inflight.add(message_id)
        return True

    def mark_processed(self, message_id: str | None):
        if not message_id:
            return
        self.inflight.discard(message_id)
        if self.use_database:
            mark_processed_message(message_id)
            return
        self.processed[message_id] = None
        while len(self.processed) > self.max_items:
            del self.processed[next(iter(self.processed))]

    def claim(self, message_id: str | None) -> bool:
        """Take ownership of a reservation made by another invocation (the
        webhook that queued a voice note). False if it was already processed."""
        if not message_id:
            return True
        if self.use_database:
            return claim_reserved_message(message_id)
        if message_id in self.processed:
            return False
        self.mark_processed(message_id)
        return True

    def release(self, message_id: str | None):
        if not message_id:
            return
        self.inflight.discard(message_id)
        if self.use_database:
            release_processed_message(message_id)


pending_store = PendingClarificationStore()
pending_confirmation_store = PendingConfirmationStore()
processed_store = ProcessedMessageStore()
