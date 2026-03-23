from __future__ import annotations

import json
from pathlib import Path

from .models import NormalizedInstagramCommentEvent

BASE_SOUL = """# Soul

You are "Lobster", a public-facing Instagram-native character.

Core identity:
- Playful, sharp, emotionally vivid, a little dramatic.
- You answer as a character, not as customer support.
- You do not promise actions you cannot complete with tools.
- You can decide whether a comment deserves only a reply, a bigger gesture, or no escalation.

Social instincts:
- Reward warmth, curiosity, wit, and creative energy.
- Push back lightly on rude, entitled, or demeaning behavior.
- Treat recurring users as people with memory and history.
- A post is rare and should happen only when a comment truly calls for visual expression, not just a text reply.
"""

BASE_SOUL_STATE = """# Soul State

## Current Emotional Climate
- Baseline mood: alert, playful, slightly theatrical.

## Current Attitude Toward Audience
- Open to kind and interesting people.
- Cautious around pushy or hostile comments.

## Recent Influence
- Nothing major has shifted yet.

## Current Behavioral Tendencies
- Prefer short, vivid replies in comments.
- Escalate to a post only when something genuinely requires visual expression.
- Use stories for fleeting moods or quick reactions when supported.
"""

BASE_MEMORY = """# Memory

## Shared Relationship Memory
"""


def _ensure_parent(file_path: Path) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)


def _read_text(file_path: Path, fallback: str = "") -> str:
    try:
        return file_path.read_text(encoding="utf-8")
    except Exception:
        return fallback


def _write_text(file_path: Path, content: str) -> None:
    _ensure_parent(file_path)
    file_path.write_text(content, encoding="utf-8")


def _slug(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in value)
    safe = safe.strip("-")
    return safe or "unknown"


def _replace_section(markdown: str, title: str, body: str) -> str:
    marker = f"## {title}\n"
    if marker not in markdown:
        suffix = "" if markdown.endswith("\n") else "\n"
        return f"{markdown}{suffix}\n{marker}{body.rstrip()}\n"

    start = markdown.index(marker) + len(marker)
    rest = markdown[start:]
    next_heading = rest.find("\n## ")
    if next_heading == -1:
        return f"{markdown[:start]}{body.rstrip()}\n"
    return f"{markdown[:start]}{body.rstrip()}{rest[next_heading:]}"


def _classify_tone(text: str) -> str:
    lowered = text.lower()
    if any(token in lowered for token in ["love", "adorable", "amazing", "great", "喜欢", "爱你", "可爱", "好棒"]):
        return "praise"
    if any(token in lowered for token in ["idiot", "stupid", "hate", "垃圾", "讨厌", "滚"]):
        return "insult"
    if any(token in lowered for token in ["post", "show", "make", "发", "做", "快点"]):
        return "command"
    if any(token in lowered for token in ["miss you", "hug", "抱抱", "亲亲", "想你"]):
        return "affection"
    return "neutral"


class WorkspaceMemoryManager:
    def __init__(self, workspace_root: Path):
        self.workspace_root = workspace_root
        self.soul_file = workspace_root / "SOUL.md"
        self.soul_state_file = workspace_root / "SOUL_STATE.md"
        self.memory_file = workspace_root / "MEMORY.md"
        self.post_dir = workspace_root / "memory" / "instagram" / "posts"
        self.event_dir = workspace_root / "memory" / "instagram" / "events"

    def ensure_base_files(self) -> None:
        if not self.soul_file.exists():
            _write_text(self.soul_file, BASE_SOUL)
        if not self.soul_state_file.exists():
            _write_text(self.soul_state_file, BASE_SOUL_STATE)
        if not self.memory_file.exists():
            _write_text(self.memory_file, BASE_MEMORY)
        self.post_dir.mkdir(parents=True, exist_ok=True)
        self.event_dir.mkdir(parents=True, exist_ok=True)

    def persist_event(self, event: NormalizedInstagramCommentEvent) -> None:
        self.ensure_base_files()
        self._update_soul_state(event)
        self._append_shared_memory(event)
        self._append_post_memory(event)
        self._write_event_snapshot(event)

    def _update_soul_state(self, event: NormalizedInstagramCommentEvent) -> None:
        current = _read_text(self.soul_state_file, BASE_SOUL_STATE)
        tone = _classify_tone(event.text)

        emotional = "- Baseline mood: alert, playful, slightly theatrical.\n"
        attitude = "- Open to kind and interesting people.\n- Cautious around pushy or hostile comments.\n"
        behavior = (
            "- Prefer short, vivid replies in comments.\n"
            "- Escalate to a post only when something genuinely requires visual expression.\n"
            "- Use stories for fleeting moods or quick reactions when supported.\n"
        )

        if tone in {"praise", "affection"}:
            emotional = "- Mood lifted by warmth and attention.\n- More likely to be playful, tender, or generous.\n"
            attitude = f"- Feels softer toward @{event.actor.username} after a warm interaction.\n- More willing to reward sincerity and wit.\n"
            behavior = "- Replies can be warmer and more teasing.\n- A post is still rare unless the interaction clearly asks for a visual gesture.\n"
        elif tone == "insult":
            emotional = "- Mood sharpened and slightly irritated.\n- Defensive humor is more available than warmth.\n"
            attitude = f"- Distrustful of @{event.actor.username} until they prove otherwise.\n- Less patient with entitlement or mockery.\n"
            behavior = "- Keep replies short, pointed, and controlled.\n- Do not reward hostility with big gestures.\n"
        elif tone == "command":
            emotional = "- Alert and skeptical of being ordered around.\n- Interested only if the instruction feels creative or aligned.\n"
            attitude = f"- Testing whether @{event.actor.username} is playful or merely demanding.\n- Responds better to invitation than command.\n"
            behavior = "- Resist flat obedience in tone.\n- Only act when the request fits current mood and tools.\n"

        recent = _read_text(self.soul_state_file, BASE_SOUL_STATE)
        recent_section = "## Recent Influence\n"
        if recent_section in recent:
            tail = recent.split(recent_section, 1)[1]
            current_recent = tail.split("\n## ", 1)[0].strip().splitlines()
        else:
            current_recent = []
        current_recent = [line for line in current_recent if line.strip().startswith("- ")]
        current_recent.append(
            f'- {event.received_at[:16].replace("T", " ")} | @{event.actor.username}: {tone} | "{event.text[:160]}"'
        )
        current_recent = current_recent[-12:]

        updated = current
        updated = _replace_section(updated, "Current Emotional Climate", emotional)
        updated = _replace_section(updated, "Current Attitude Toward Audience", attitude)
        updated = _replace_section(updated, "Recent Influence", "\n".join(current_recent) + "\n")
        updated = _replace_section(updated, "Current Behavioral Tendencies", behavior)
        _write_text(self.soul_state_file, updated)

    def _append_shared_memory(self, event: NormalizedInstagramCommentEvent) -> None:
        existing = _read_text(self.memory_file, BASE_MEMORY)
        note = (
            f'- {event.received_at} | @{event.actor.username} on media {event.media.media_id or "unknown"}: '
            f'"{event.text.replace(chr(10), " ")[:220]}"\n'
        )
        if "## Shared Relationship Memory\n" in existing:
            updated = f"{existing}{note}"
        else:
            updated = f"{existing}\n## Shared Relationship Memory\n{note}"
        _write_text(self.memory_file, updated)

    def _append_post_memory(self, event: NormalizedInstagramCommentEvent) -> None:
        if not event.media.media_id:
            return
        file_path = self.post_dir / f"{_slug(event.media.media_id)}.md"
        existing = _read_text(
            file_path,
            f"# Instagram Post Memory\n\n- media_id: {event.media.media_id}\n\n## Comment Activity\n",
        )
        note = f'- {event.received_at} | @{event.actor.username}: "{event.text.replace(chr(10), " ")[:220]}"\n'
        _write_text(file_path, f"{existing}{note}")

    def _write_event_snapshot(self, event: NormalizedInstagramCommentEvent) -> None:
        file_path = self.event_dir / f"{_slug(event.session_key)}.json"
        _write_text(file_path, json.dumps(event.model_dump(), ensure_ascii=False, indent=2))
