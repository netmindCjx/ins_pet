import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path


class GatewayStateStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.processed_events_file = self.root / "processed_events.json"
        self.rate_limit_file = self.root / "rate_limit.json"
        self.meta_file = self.root / "meta.json"

    def _read_json(self, path: Path, fallback):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return fallback

    def _write_json(self, path: Path, value) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_last_post_action_at(self) -> datetime | None:
        data = self._read_json(self.meta_file, {})
        raw_ts = data.get("last_post_action_at")
        if not raw_ts:
            return None
        try:
            return datetime.fromisoformat(raw_ts)
        except Exception:
            return None

    def mark_post_action(self, when: datetime | None = None) -> None:
        when = when or datetime.now(timezone.utc)
        data = self._read_json(self.meta_file, {})
        data["last_post_action_at"] = when.isoformat()
        self._write_json(self.meta_file, data)

    def has_processed(self, event_id: str) -> bool:
        data = self._read_json(self.processed_events_file, {"event_ids": []})
        return event_id in set(data.get("event_ids", []))

    def mark_processed(self, event_id: str) -> None:
        data = self._read_json(self.processed_events_file, {"event_ids": []})
        event_ids = list(dict.fromkeys([*data.get("event_ids", []), event_id]))
        event_ids = event_ids[-5000:]
        self._write_json(self.processed_events_file, {"event_ids": event_ids})

    def is_rate_limited(
        self,
        actor_key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> bool:
        data = self._read_json(self.rate_limit_file, {})
        now = datetime.now(timezone.utc)
        window_start = now - timedelta(seconds=window_seconds)
        actor_events = data.get(actor_key, [])
        valid_events = []
        for raw_ts in actor_events:
            try:
                ts = datetime.fromisoformat(raw_ts)
            except Exception:
                continue
            if ts >= window_start:
                valid_events.append(ts.isoformat())

        if len(valid_events) >= limit:
            data[actor_key] = valid_events
            self._write_json(self.rate_limit_file, data)
            return True

        valid_events.append(now.isoformat())
        data[actor_key] = valid_events

        compacted: dict[str, list[str]] = defaultdict(list)
        for key, timestamps in data.items():
            for raw_ts in timestamps:
                try:
                    ts = datetime.fromisoformat(raw_ts)
                except Exception:
                    continue
                if ts >= window_start:
                    compacted[key].append(ts.isoformat())

        self._write_json(self.rate_limit_file, compacted)
        return False
