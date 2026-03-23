"""
Pydantic models for Instagram Graph API.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class MediaType(str, Enum):
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    CAROUSEL_ALBUM = "CAROUSEL_ALBUM"


class InsightMetric(str, Enum):
    IMPRESSIONS = "impressions"
    REACH = "reach"
    LIKES = "likes"
    COMMENTS = "comments"
    SHARES = "shares"
    SAVED = "saved"
    VIDEO_VIEWS = "video_views"
    PROFILE_VISITS = "profile_visits"
    WEBSITE_CLICKS = "website_clicks"


class InsightPeriod(str, Enum):
    DAY = "day"
    WEEK = "week"
    DAYS_28 = "days_28"
    LIFETIME = "lifetime"


class InstagramProfile(BaseModel):
    id: str
    username: str
    name: Optional[str] = None
    biography: Optional[str] = None
    website: Optional[str] = None
    followers_count: Optional[int] = None
    follows_count: Optional[int] = None
    media_count: Optional[int] = None
    profile_picture_url: Optional[str] = None


class InstagramMedia(BaseModel):
    id: str
    media_type: MediaType
    media_url: Optional[str] = None
    permalink: Optional[str] = None
    thumbnail_url: Optional[str] = None
    caption: Optional[str] = None
    timestamp: Optional[datetime] = None
    like_count: Optional[int] = None
    comments_count: Optional[int] = None

    @field_validator("timestamp", mode="before")
    @classmethod
    def parse_timestamp(cls, v):
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v


class InstagramComment(BaseModel):
    id: str
    text: Optional[str] = None
    username: Optional[str] = None
    timestamp: Optional[datetime] = None
    like_count: Optional[int] = None
    hidden: Optional[bool] = None
    replies: Optional[List[Dict[str, Any]]] = None

    @field_validator("timestamp", mode="before")
    @classmethod
    def parse_timestamp(cls, v):
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v


class MediaInsight(BaseModel):
    name: str
    period: str
    values: List[Dict[str, Any]]
    title: str
    description: str


class AccountInsight(BaseModel):
    name: str
    period: str
    values: Optional[List[Dict[str, Any]]] = None
    total_value: Optional[Dict[str, Any]] = None
    title: Optional[str] = None
    description: Optional[str] = None
    id: Optional[str] = None


class FacebookPage(BaseModel):
    id: str
    name: str
    access_token: Optional[str] = None
    instagram_business_account: Optional[Dict[str, str]] = None


class InstagramMessage(BaseModel):
    id: str
    from_id: str = Field(..., alias="from")
    to: List[Dict[str, str]]
    message: Optional[str] = None
    created_time: datetime
    attachments: Optional[List[Dict[str, Any]]] = None

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("created_time", mode="before")
    @classmethod
    def parse_created_time(cls, v):
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v


class InstagramConversation(BaseModel):
    id: str
    updated_time: datetime
    messages: Optional[List[InstagramMessage]] = None
    message_count: Optional[int] = None

    @field_validator("updated_time", mode="before")
    @classmethod
    def parse_updated_time(cls, v):
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v
