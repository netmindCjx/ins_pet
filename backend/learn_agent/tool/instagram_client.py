"""
Instagram Graph API client (synchronous).
"""

import json
import logging
import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from .instagram_models import (
    AccountInsight,
    FacebookPage,
    InsightMetric,
    InsightPeriod,
    InstagramComment,
    InstagramConversation,
    InstagramMedia,
    InstagramMessage,
    InstagramProfile,
    MediaInsight,
)

logger = logging.getLogger(__name__)

GRAPH_API_VERSION = "v22.0"
INSTAGRAM_BASE_URL = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
FACEBOOK_BASE_URL = f"https://graph.facebook.com/{GRAPH_API_VERSION}"


class InstagramAPIError(Exception):
    def __init__(self, message: str, error_code: Optional[int] = None):
        self.message = message
        self.error_code = error_code
        super().__init__(self.message)


class InstagramClient:
    """Synchronous Instagram Graph API client."""

    def __init__(
        self,
        access_token: Optional[str] = None,
        business_account_id: Optional[str] = None,
        cache_ttl_seconds: int = 300,
    ):
        self.access_token = access_token or os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
        self.business_account_id = business_account_id or os.getenv(
            "INSTAGRAM_BUSINESS_ACCOUNT_ID", ""
        )
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache: Dict[str, Dict[str, Any]] = {}

        self.client = httpx.Client(
            timeout=httpx.Timeout(30.0),
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
        )

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    # ──────────────────────── internals ────────────────────────

    def _cache_key(self, endpoint: str, params: Dict[str, Any]) -> str:
        p = {k: v for k, v in params.items() if k != "access_token"}
        return f"{endpoint}?{urlencode(sorted(p.items()))}"

    def _cache_get(self, key: str) -> Optional[Any]:
        entry = self._cache.get(key)
        if not entry:
            return None
        if datetime.utcnow() > datetime.fromisoformat(entry["expires_at"]):
            del self._cache[key]
            return None
        return entry["data"]

    def _cache_set(self, key: str, data: Any) -> None:
        expires = datetime.utcnow() + timedelta(seconds=self.cache_ttl_seconds)
        self._cache[key] = {"data": data, "expires_at": expires.isoformat()}

    def _request(
        self,
        method: str,
        endpoint: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
        use_cache: bool = True,
        use_facebook_api: bool = False,
    ) -> Dict[str, Any]:
        params = params or {}
        params.setdefault("access_token", self.access_token)

        base = FACEBOOK_BASE_URL if use_facebook_api else INSTAGRAM_BASE_URL
        url = f"{base}/{endpoint}"

        key = self._cache_key(endpoint, params)
        if method.upper() == "GET" and use_cache:
            cached = self._cache_get(key)
            if cached is not None:
                logger.debug("Cache hit: %s", endpoint)
                return cached

        try:
            if method.upper() == "GET":
                resp = self.client.get(url, params=params)
            elif method.upper() == "POST":
                resp = (
                    self.client.post(url, params=params, json=data)
                    if data
                    else self.client.post(url, params=params)
                )
            else:
                raise ValueError(f"Unsupported method: {method}")

            if resp.status_code == 429:
                raise InstagramAPIError("Rate limit exceeded", 429)

            result = resp.json()

            if "error" in result:
                err = result["error"]
                raise InstagramAPIError(
                    err.get("message", "Unknown error"), err.get("code")
                )

            if method.upper() == "GET" and use_cache:
                self._cache_set(key, result)

            return result

        except httpx.RequestError as e:
            raise InstagramAPIError(f"HTTP request failed: {e}")
        except json.JSONDecodeError as e:
            raise InstagramAPIError(f"Invalid JSON response: {e}")

    # ──────────────────────── API methods ────────────────────────

    def get_profile(self, account_id: Optional[str] = None) -> InstagramProfile:
        """Get Instagram business profile."""
        account_id = account_id or self.business_account_id
        if not account_id:
            raise InstagramAPIError("INSTAGRAM_BUSINESS_ACCOUNT_ID not set")

        fields = [
            "id", "username", "name", "biography", "website",
            "profile_picture_url", "followers_count", "follows_count", "media_count",
        ]
        data = self._request("GET", account_id, params={"fields": ",".join(fields)})
        return InstagramProfile(**data)

    def get_media_posts(
        self,
        account_id: Optional[str] = None,
        limit: int = 25,
        after: Optional[str] = None,
    ) -> List[InstagramMedia]:
        """Get recent media posts."""
        account_id = account_id or self.business_account_id
        if not account_id:
            raise InstagramAPIError("INSTAGRAM_BUSINESS_ACCOUNT_ID not set")

        fields = [
            "id", "media_type", "media_url", "permalink", "thumbnail_url",
            "caption", "timestamp", "like_count", "comments_count",
        ]
        params: Dict[str, Any] = {"fields": ",".join(fields), "limit": min(limit, 100)}
        if after:
            params["after"] = after

        data = self._request("GET", f"{account_id}/media", params=params)
        return [InstagramMedia(**item) for item in data.get("data", [])]

    def get_media_comments(
        self,
        media_id: str,
        limit: int = 25,
        after: Optional[str] = None,
        include_replies: bool = False,
    ) -> List[InstagramComment]:
        """Get comments on a media post."""
        fields = ["id", "text", "username", "timestamp", "like_count", "hidden"]
        if include_replies:
            fields.append("replies{id,text,username,timestamp,like_count}")

        params: Dict[str, Any] = {"fields": ",".join(fields), "limit": min(limit, 100)}
        if after:
            params["after"] = after

        data = self._request("GET", f"{media_id}/comments", params=params)
        comments = []
        for item in data.get("data", []):
            if "replies" in item:
                item["replies"] = item["replies"].get("data", [])
            comments.append(InstagramComment(**item))
        return comments

    def get_media_insights(
        self, media_id: str, metrics: Optional[List[InsightMetric]] = None
    ) -> List[MediaInsight]:
        """Get insights for a media post."""
        if not metrics:
            metrics = [
                InsightMetric.REACH,
                InsightMetric.LIKES,
                InsightMetric.COMMENTS,
                InsightMetric.SHARES,
                InsightMetric.SAVED,
            ]
        params = {"metric": ",".join(m.value for m in metrics)}
        data = self._request("GET", f"{media_id}/insights", params=params)
        return [MediaInsight(**item) for item in data.get("data", [])]

    def get_account_insights(
        self,
        account_id: Optional[str] = None,
        metrics: Optional[List[str]] = None,
        period: InsightPeriod = InsightPeriod.DAY,
    ) -> List[AccountInsight]:
        """Get account-level insights."""
        account_id = account_id or self.business_account_id
        if not account_id:
            raise InstagramAPIError("INSTAGRAM_BUSINESS_ACCOUNT_ID not set")

        if not metrics:
            metrics = ["reach", "profile_views", "website_clicks"]

        params = {
            "metric": ",".join(metrics),
            "period": period.value,
            "metric_type": "total_value",
        }
        data = self._request("GET", f"{account_id}/insights", params=params)
        return [AccountInsight(**item) for item in data.get("data", [])]

    def publish_media(
        self,
        image_url: Optional[str] = None,
        video_url: Optional[str] = None,
        caption: Optional[str] = None,
        location_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Publish a photo or video to Instagram."""
        account_id = self.business_account_id
        if not account_id:
            raise InstagramAPIError("INSTAGRAM_BUSINESS_ACCOUNT_ID not set")
        if not image_url and not video_url:
            raise InstagramAPIError("Either image_url or video_url is required")

        # Step 1: Create container
        container_data: Dict[str, Any] = {"caption": caption or ""}
        if image_url:
            container_data["image_url"] = image_url
        else:
            container_data["video_url"] = video_url
        if location_id:
            container_data["location_id"] = location_id

        container = self._request("POST", f"{account_id}/media", data=container_data)
        container_id = container["id"]

        # Step 2: Publish
        publish = self._request(
            "POST", f"{account_id}/media_publish", data={"creation_id": container_id}
        )
        return {"id": publish["id"], "success": True}

    def get_account_pages(self) -> List[FacebookPage]:
        """Get Facebook pages connected to this account."""
        data = self._request(
            "GET", "me/accounts", params={"fields": "id,name,access_token,instagram_business_account"}, use_cache=False
        )
        return [FacebookPage(**item) for item in data.get("data", [])]

    def _get_page_token(self, page_id: Optional[str] = None) -> tuple[str, str]:
        """Return (page_id, page_access_token) for the first linked Facebook Page."""
        pages = self.get_account_pages()
        if not pages:
            raise InstagramAPIError("No Facebook pages found")
        page = next((p for p in pages if p.id == page_id), pages[0]) if page_id else pages[0]
        if not page.access_token:
            raise InstagramAPIError("Page access token not available — ensure pages_show_list permission is granted")
        return page.id, page.access_token

    def get_conversations(
        self, page_id: Optional[str] = None, limit: int = 25
    ) -> List[InstagramConversation]:
        """Get Instagram DM conversations (requires instagram_manage_messages)."""
        page_id, page_token = self._get_page_token(page_id)
        params = {
            "platform": "instagram",
            "fields": "id,updated_time,message_count",
            "limit": min(limit, 100),
            "access_token": page_token,
        }
        data = self._request(
            "GET", f"{page_id}/conversations", params=params, use_facebook_api=True, use_cache=False
        )
        return [InstagramConversation(**item) for item in data.get("data", [])]

    def get_conversation_messages(
        self, conversation_id: str, limit: int = 25
    ) -> List[InstagramMessage]:
        """Get messages in a conversation (requires instagram_manage_messages)."""
        _, page_token = self._get_page_token()
        params = {
            "fields": "id,from,to,message,created_time,attachments",
            "limit": min(limit, 100),
            "access_token": page_token,
        }
        data = self._request(
            "GET", f"{conversation_id}/messages", params=params, use_facebook_api=True, use_cache=False
        )
        messages = []
        for item in data.get("data", []):
            item["from"] = item.get("from", {}).get("id", "")
            item["to"] = item.get("to", {}).get("data", [])
            messages.append(InstagramMessage(**item))
        return messages

    def send_dm(self, recipient_id: str, message: str) -> Dict[str, Any]:
        """Send an Instagram direct message (requires instagram_manage_messages)."""
        page_id, page_token = self._get_page_token()
        message_data = {
            "recipient": {"id": recipient_id},
            "message": {"text": message},
        }
        data = self._request(
            "POST", f"{page_id}/messages", data=message_data,
            params={"access_token": page_token}, use_facebook_api=True
        )
        return {
            "message_id": data.get("message_id", ""),
            "recipient_id": recipient_id,
            "success": True,
        }

    def reply_to_comment(self, comment_id: str, message: str) -> Dict[str, Any]:
        """回复某条评论"""
        data = self._request(
            "POST", f"{comment_id}/replies", data={"message": message}
        )
        return {"id": data.get("id", ""), "success": True}

    def validate_token(self) -> bool:
        """Check if the access token is valid."""
        try:
            self._request("GET", "me", params={"fields": "id"}, use_cache=False)
            return True
        except InstagramAPIError:
            return False

    # ──────────────────────── Token utilities ────────────────────────

    def exchange_long_lived_token(
        self,
        short_lived_token: str,
        app_id: Optional[str] = None,
        app_secret: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Exchange a short-lived User Token for a 60-day long-lived token.

        Returns dict with keys: access_token, token_type, expires_in
        """
        app_id = app_id or os.getenv("FACEBOOK_APP_ID", "")
        app_secret = app_secret or os.getenv("FACEBOOK_APP_SECRET", "")
        if not app_id or not app_secret:
            raise InstagramAPIError("FACEBOOK_APP_ID and FACEBOOK_APP_SECRET must be set")

        resp = self.client.get(
            "https://graph.facebook.com/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": app_id,
                "client_secret": app_secret,
                "fb_exchange_token": short_lived_token,
            },
        )
        data = resp.json()
        if "error" in data:
            raise InstagramAPIError(data["error"].get("message", "Token exchange failed"))
        return data

    def get_page_tokens(self, long_lived_user_token: str) -> List[Dict[str, Any]]:
        """
        Get permanent Page Access Tokens using a long-lived User Token.

        Returns list of pages, each with: id, name, access_token (permanent)
        """
        resp = self.client.get(
            "https://graph.facebook.com/me/accounts",
            params={
                "access_token": long_lived_user_token,
                "fields": "id,name,access_token,instagram_business_account",
            },
        )
        data = resp.json()
        if "error" in data:
            raise InstagramAPIError(data["error"].get("message", "Failed to get page tokens"))
        return data.get("data", [])
