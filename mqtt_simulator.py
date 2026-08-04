import copy
import json
import threading
from datetime import datetime, timezone


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MQTTSimulator:
    """Small in-process Pub/Sub trace used by the presenter MVP."""

    def __init__(self, lock=None):
        self.messages = []
        self.sequence = 0
        self._lock = lock or threading.RLock()

    def publish(
        self,
        topic,
        payload,
        direction="device→server",
        qos=1,
        correlation_id=None,
        ack_state="observed",
        retained=False,
        retry_count=0,
        replayed=False,
    ):
        with self._lock:
            self.sequence += 1
            message = {
                "id": self.sequence,
                "topic": topic,
                "payload": payload,
                "direction": direction,
                "qos": qos,
                "transport": "MQTT SIMULATOR",
                "correlation_id": correlation_id,
                "ack_state": ack_state,
                "retained": bool(retained),
                "retry_count": retry_count,
                "replayed": bool(replayed),
                "created_at": now_iso(),
            }
            self.messages.insert(0, copy.deepcopy(message))
            self.messages = self.messages[:100]
            return copy.deepcopy(message)

    def recent(self, limit=20):
        with self._lock:
            return copy.deepcopy(self.messages[:limit])

    def snapshot(self):
        with self._lock:
            return {
                "messages": copy.deepcopy(self.messages),
                "sequence": self.sequence,
            }

    def restore(self, snapshot):
        with self._lock:
            self.messages = copy.deepcopy(snapshot["messages"])
            self.sequence = snapshot["sequence"]

    def clear(self):
        with self._lock:
            self.messages.clear()
            self.sequence = 0


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
