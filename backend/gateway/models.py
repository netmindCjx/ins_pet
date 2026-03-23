from typing import Literal

from pydantic import BaseModel, Field


class Actor(BaseModel):
    username: str = "unknown"


class MediaRef(BaseModel):
    media_id: str | None = None


class ModerationDecision(BaseModel):
    allowed: bool
    reasons: list[str] = Field(default_factory=list)


class NormalizedInstagramCommentEvent(BaseModel):
    event_type: Literal["instagram_comment"] = "instagram_comment"
    event_id: str
    source: Literal["instagram"]
    comment_id: str
    parent_comment_id: str | None = None
    text: str
    actor: Actor
    media: MediaRef
    received_at: str
    session_key: str
    moderation: ModerationDecision
    raw_value: dict


class NormalizedInstagramDMEvent(BaseModel):
    event_type: Literal["instagram_dm"] = "instagram_dm"
    event_id: str
    source: Literal["instagram"]
    sender_id: str          # Instagram Scoped User ID (IGSID)
    recipient_id: str
    text: str
    received_at: str
    session_key: str
    moderation: ModerationDecision
    raw_value: dict
