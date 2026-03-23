"""
Instagram Toolkit - wraps InstagramClient as agent-callable tools.
"""

import json
from typing import Optional

from .toolkit import Toolkit
from .instagram_client import InstagramClient, InstagramAPIError


class InstagramTool(Toolkit):
    def __init__(self, **kwargs):
        super().__init__(
            name="InstagramTool",
            tools=[
                self.instagram_get_profile,
                self.instagram_get_media_posts,
                self.instagram_get_media_comments,
                self.instagram_get_account_insights,
                self.instagram_publish_media,
                self.instagram_get_conversations,
                self.instagram_get_conversation_messages,
                self.instagram_send_dm,
            ],
            **kwargs,
        )
        self._client = InstagramClient()

    def instagram_get_conversations(self, limit: int = 25) -> str:
        """
        获取 Instagram 账号的私信会话列表，返回最近的对话及消息数量。

        Args:
            limit (int): 返回的会话数量，最多 100，默认 25
        Returns:
            str: JSON 格式的会话列表，包含会话 ID、更新时间、消息数量
        """
        try:
            conversations = self._client.get_conversations(limit=limit)
            return json.dumps(
                [c.model_dump() for c in conversations], ensure_ascii=False, default=str
            )
        except InstagramAPIError as e:
            return json.dumps({"error": e.message}, ensure_ascii=False)

    def instagram_get_conversation_messages(
        self, conversation_id: str, limit: int = 25
    ) -> str:
        """
        读取某个私信会话的消息内容。需要先用 instagram_get_conversations 获取会话 ID。

        Args:
            conversation_id (str): 会话 ID（从 instagram_get_conversations 获取）
            limit (int): 返回的消息数量，最多 100，默认 25
        Returns:
            str: JSON 格式的消息列表，包含发送者、内容、时间
        """
        try:
            messages = self._client.get_conversation_messages(
                conversation_id=conversation_id, limit=limit
            )
            return json.dumps(
                [m.model_dump() for m in messages], ensure_ascii=False, default=str
            )
        except InstagramAPIError as e:
            return json.dumps({"error": e.message}, ensure_ascii=False)

    def instagram_get_profile(self, account_id: str = "") -> str:
        """
        获取 Instagram 商业账号的基本信息，包括用户名、粉丝数、简介等。

        Args:
            account_id (str): Instagram 商业账号 ID，留空则使用环境变量中的默认账号
        Returns:
            str: JSON 格式的账号信息
        """
        try:
            profile = self._client.get_profile(account_id or None)
            return json.dumps(profile.model_dump(), ensure_ascii=False, default=str)
        except InstagramAPIError as e:
            return json.dumps({"error": e.message}, ensure_ascii=False)

    def instagram_get_media_posts(self, limit: int = 10) -> str:
        """
        获取 Instagram 账号最近发布的帖子列表。

        Args:
            limit (int): 返回的帖子数量，最多 100，默认 10
        Returns:
            str: JSON 格式的帖子列表
        """
        try:
            posts = self._client.get_media_posts(limit=limit)
            return json.dumps(
                [p.model_dump() for p in posts], ensure_ascii=False, default=str
            )
        except InstagramAPIError as e:
            return json.dumps({"error": e.message}, ensure_ascii=False)

    def instagram_get_media_comments(
        self, media_id: str, limit: int = 25, include_replies: bool = False
    ) -> str:
        """
        获取某条 Instagram 帖子的评论列表。

        Args:
            media_id (str): 帖子的 ID
            limit (int): 返回的评论数量，默认 25
            include_replies (bool): 是否包含回复，默认 False
        Returns:
            str: JSON 格式的评论列表
        """
        try:
            comments = self._client.get_media_comments(
                media_id=media_id, limit=limit, include_replies=include_replies
            )
            return json.dumps(
                [c.model_dump() for c in comments], ensure_ascii=False, default=str
            )
        except InstagramAPIError as e:
            return json.dumps({"error": e.message}, ensure_ascii=False)

    def instagram_get_account_insights(self, period: str = "day") -> str:
        """
        获取 Instagram 账号级别的数据分析，如触达人数、主页访问量、网站点击量。

        Args:
            period (str): 统计周期，可选 day / week / days_28，默认 day
        Returns:
            str: JSON 格式的数据分析结果
        """
        from .instagram_models import InsightPeriod

        period_map = {
            "day": InsightPeriod.DAY,
            "week": InsightPeriod.WEEK,
            "days_28": InsightPeriod.DAYS_28,
        }
        p = period_map.get(period, InsightPeriod.DAY)

        try:
            insights = self._client.get_account_insights(period=p)
            return json.dumps(
                [i.model_dump() for i in insights], ensure_ascii=False, default=str
            )
        except InstagramAPIError as e:
            return json.dumps({"error": e.message}, ensure_ascii=False)

    def instagram_publish_media(
        self,
        image_url: str = "",
        video_url: str = "",
        caption: str = "",
    ) -> str:
        """
        发布一张图片或视频到 Instagram 账号。图片必须是公开可访问的 URL。

        Args:
            image_url (str): 图片的公开 URL（与 video_url 二选一）
            video_url (str): 视频的公开 URL（与 image_url 二选一）
            caption (str): 帖子文案，最多 2200 字符
        Returns:
            str: JSON 格式的发布结果，包含帖子 ID
        """
        try:
            result = self._client.publish_media(
                image_url=image_url or None,
                video_url=video_url or None,
                caption=caption,
            )
            return json.dumps(result, ensure_ascii=False)
        except InstagramAPIError as e:
            return json.dumps({"error": e.message}, ensure_ascii=False)

    def instagram_send_dm(self, recipient_id: str, message: str) -> str:
        """
        向 Instagram 用户发送私信（DM）。需要 instagram_manage_messages 高级权限。

        Args:
            recipient_id (str): 接收方的 Instagram Scoped User ID (IGSID)
            message (str): 要发送的消息文本，最多 1000 字符
        Returns:
            str: JSON 格式的发送结果
        """
        try:
            result = self._client.send_dm(
                recipient_id=recipient_id, message=message
            )
            return json.dumps(result, ensure_ascii=False)
        except InstagramAPIError as e:
            return json.dumps({"error": e.message}, ensure_ascii=False)
