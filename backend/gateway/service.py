import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from .config import GatewayConfig
from .models import Actor, MediaRef, ModerationDecision, NormalizedInstagramCommentEvent, NormalizedInstagramDMEvent
from .post_actions import InstagramPostActionService
from .store import GatewayStateStore
from .workspace_memory import WorkspaceMemoryManager
from learn_agent.tool.instagram_client import InstagramAPIError, InstagramClient

logger = logging.getLogger(__name__)


class InstagramGatewayService:
    def __init__(self, config: GatewayConfig):
        self.config = config
        self.store = GatewayStateStore(config.state_dir)
        self.workspace_memory = WorkspaceMemoryManager(config.openclaw_workspace_dir)
        self.post_actions = InstagramPostActionService(config)

    def _extract_openclaw_reply(self, payload: dict[str, Any]) -> str:
        content = (
            payload.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        content = (content or "").strip()
        if not content or content == "No response from OpenClaw.":
            return ""
        return content

    def _fetch_recent_comment_values(
        self,
        *,
        media_limit: int,
        comments_per_media: int,
    ) -> list[dict[str, Any]]:
        values: list[dict[str, Any]] = []
        with InstagramClient() as client:
            business_username = client.get_profile().username
            media_posts = client.get_media_posts(limit=media_limit)
            for media in media_posts:
                comments = client.get_media_comments(
                    media.id,
                    limit=comments_per_media,
                    include_replies=True,
                )
                for comment in comments:
                    if (comment.username or "").lower() != business_username.lower():
                        values.append(
                            {
                                "id": comment.id,
                                "text": comment.text or "",
                                "from": {"username": comment.username or "unknown"},
                                "media": {"id": media.id},
                                "timestamp": comment.timestamp.isoformat() if comment.timestamp else None,
                            }
                        )
                    for reply in comment.replies or []:
                        reply_username = str(reply.get("username") or "unknown")
                        if reply_username.lower() == business_username.lower():
                            continue
                        values.append(
                            {
                                "id": str(reply.get("id", "")),
                                "parent_id": comment.id,
                                "text": str(reply.get("text", "")),
                                "from": {"username": reply_username},
                                "media": {"id": media.id},
                                "timestamp": str(reply.get("timestamp", "")) or None,
                            }
                        )
        values.sort(key=lambda item: item.get("timestamp") or "")
        return values

    def _publish_comment_reply(self, comment_id: str, reply_text: str) -> dict[str, Any]:
        if not self.config.enable_comment_reply_publish:
            return {"published": False, "reason": "comment_reply_publish_disabled"}
        if not reply_text:
            return {"published": False, "reason": "empty_reply"}

        reply_text = reply_text[:1000]
        with InstagramClient() as client:
            result = client.reply_to_comment(comment_id=comment_id, message=reply_text)
        return {"published": True, **result}

    def _maybe_publish_post(
        self,
        *,
        event: NormalizedInstagramCommentEvent,
        reply_text: str,
    ) -> dict[str, Any]:
        if not self.config.enable_post_actions:
            return {"published": False, "reason": "post_actions_disabled"}
        if not self.config.public_base_url:
            return {"published": False, "reason": "public_base_url_missing"}

        last_post_at = self.store.get_last_post_action_at()
        now = datetime.now(timezone.utc)
        if last_post_at and now - last_post_at < timedelta(seconds=self.config.post_action_cooldown_seconds):
            return {"published": False, "reason": "post_action_cooldown"}

        soul_state = self.workspace_memory.soul_state_file.read_text(encoding="utf-8")
        memory_text = self.workspace_memory.memory_file.read_text(encoding="utf-8")
        plan = self.post_actions.decide_post_action(
            event=event,
            reply_text=reply_text,
            soul_state=soul_state,
            memory_text=memory_text,
        )
        if not plan.should_post:
            return {"published": False, "reason": plan.reason or "decision_declined"}
        if not plan.caption or not plan.image_prompt:
            return {"published": False, "reason": "incomplete_post_plan"}

        # append triggering comment attribution
        caption = plan.caption
        username = event.actor.username
        if username and username != "unknown":
            attribution = f"@{username}'s comment: {event.text}"
            caption = f"{caption}\n\n{attribution}"

        image_path = self.post_actions.generate_post_image(plan.image_prompt)
        publish_result = self.post_actions.publish_post(
            image_path=image_path,
            caption=caption[:2200],
        )
        self.store.mark_post_action(now)
        return {
            "published": True,
            "reason": plan.reason,
            "caption": plan.caption,
            "image_prompt": plan.image_prompt,
            "image_path": str(image_path),
            **publish_result,
        }

    def _process_event(self, event: NormalizedInstagramCommentEvent) -> dict[str, Any]:
        accepted, reasons = self.should_accept_event(event)
        logger.info(
            "Instagram comment webhook received comment_id=%s username=%s media_id=%s text=%r accepted=%s reasons=%s",
            event.comment_id,
            event.actor.username,
            event.media.media_id,
            event.text[:200],
            accepted,
            reasons,
        )
        result: dict[str, Any] = {
            "event_id": event.event_id,
            "comment_id": event.comment_id,
            "username": event.actor.username,
            "accepted": accepted,
            "reasons": reasons,
            "session_key": event.session_key,
        }

        if accepted:
            self.workspace_memory.persist_event(event)
            forward_result = self.forward_to_openclaw(event, reasons)
            result["forward"] = forward_result
            reply_text = self._extract_openclaw_reply(forward_result)
            result["reply_text"] = reply_text
            if reply_text:
                try:
                    reply_target_id = event.parent_comment_id or event.comment_id
                    publish_result = self._publish_comment_reply(reply_target_id, reply_text)
                    result["publish"] = publish_result
                    logger.info(
                        "Instagram comment reply published comment_id=%s username=%s result=%s",
                        event.comment_id,
                        event.actor.username,
                        publish_result,
                    )
                except InstagramAPIError as exc:
                    result["publish"] = {"published": False, "error": exc.message}
                    logger.exception(
                        "Instagram comment reply publish failed comment_id=%s username=%s",
                        event.comment_id,
                        event.actor.username,
                    )
                try:
                    post_result = self._maybe_publish_post(event=event, reply_text=reply_text)
                    result["post_action"] = post_result
                    if post_result.get("published"):
                        logger.info(
                            "Instagram feed post published trigger_comment_id=%s username=%s media_id=%s post_id=%s",
                            event.comment_id,
                            event.actor.username,
                            event.media.media_id,
                            post_result.get("id"),
                        )
                except Exception:
                    result["post_action"] = {"published": False, "reason": "post_action_error"}
                    logger.exception(
                        "Instagram post action failed comment_id=%s username=%s",
                        event.comment_id,
                        event.actor.username,
                    )
            self.store.mark_processed(event.event_id)
        else:
            logger.info("Instagram event dropped: %s", result)

        return result

    def verify_signature(self, body: bytes, signature_header: str) -> bool:
        if not self.config.enable_signature_verification or not self.config.app_secret:
            return True
        expected = "sha256=" + hmac.new(
            self.config.app_secret.encode(), body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(signature_header, expected)

    def parse_comment_events(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                if change.get("field") != "comments":
                    continue
                value = change.get("value", {})
                if value.get("id") and value.get("text"):
                    events.append(value)
        return events

    def moderate_comment(self, text: str) -> ModerationDecision:
        lowered = text.lower()
        reasons: list[str] = []
        if len(text) > self.config.moderation_max_length:
            reasons.append("comment_too_long")
        for blocked in self.config.moderation_blocklist:
            if blocked.lower() in lowered:
                reasons.append(f"blocked_keyword:{blocked}")
        return ModerationDecision(allowed=not reasons, reasons=reasons)

    def normalize_comment_event(self, value: dict[str, Any]) -> NormalizedInstagramCommentEvent:
        comment_id = str(value.get("id", ""))
        actor = value.get("from", {}) or {}
        media = value.get("media", {}) or {}
        username = str(actor.get("username", "unknown"))
        moderation = self.moderate_comment(str(value.get("text", "")))
        return NormalizedInstagramCommentEvent(
            event_id=f"ig-comment:{comment_id}",
            source="instagram",
            comment_id=comment_id,
            parent_comment_id=str(value.get("parent_id", "")) or None,
            text=str(value.get("text", "")),
            actor=Actor(username=username),
            media=MediaRef(media_id=str(media.get("id", "")) or None),
            received_at=datetime.now(timezone.utc).isoformat(),
            session_key=f"{self.config.session_key_prefix}{username}",
            moderation=moderation,
            raw_value=value,
        )

    def should_accept_event(self, event: NormalizedInstagramCommentEvent) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        if self.store.has_processed(event.event_id):
            reasons.append("duplicate_event")
        actor_key = event.actor.username
        if self.store.is_rate_limited(
            actor_key,
            limit=self.config.rate_limit_count,
            window_seconds=self.config.rate_limit_window_seconds,
        ):
            reasons.append("rate_limited")
        if not event.moderation.allowed:
            reasons.extend(event.moderation.reasons)
        return not reasons, reasons

    def build_openclaw_payload(self, event: NormalizedInstagramCommentEvent, reasons: list[str]) -> dict[str, Any]:
        user_message = (
            "You are handling a sanitized Instagram gateway event.\n"
            "You can do more than write text.\n"
            "Available capabilities through the gateway include:\n"
            "- replying to the current comment thread\n"
            "- updating shared soul and memory state\n"
            "- publishing a feed post with a generated image when a comment truly justifies a visual response\n"
            "Do not falsely claim that you are unable to post, unable to generate an image, or limited to text only.\n"
            "Default to comment replies, but if a comment clearly calls for a visual post, you may support that direction.\n\n"
            "BEGIN_INSTAGRAM_GATEWAY_EVENT\n"
            f"{json.dumps(event.model_dump(), ensure_ascii=False)}\n"
            "END_INSTAGRAM_GATEWAY_EVENT\n"
            "BEGIN_GATEWAY_DECISIONS\n"
            f"{json.dumps({'accepted': not reasons, 'reasons': reasons}, ensure_ascii=False)}\n"
            "END_GATEWAY_DECISIONS"
        )
        return {
            "model": self.config.openclaw_model,
            "messages": [{"role": "user", "content": user_message}],
        }

    def forward_to_openclaw(self, event: NormalizedInstagramCommentEvent, reasons: list[str]) -> dict[str, Any]:
        if not self.config.enable_auto_forward:
            return {"forwarded": False, "reason": "auto_forward_disabled"}
        if not self.config.openclaw_gateway_token:
            raise RuntimeError("OPENCLAW_GATEWAY_TOKEN is required to forward events")

        payload = self.build_openclaw_payload(event, reasons)
        headers = {
            "Authorization": f"Bearer {self.config.openclaw_gateway_token}",
            "Content-Type": "application/json",
            "x-openclaw-agent-id": self.config.openclaw_agent_id,
            "x-openclaw-session-key": event.session_key,
        }
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                f"{self.config.openclaw_base_url.rstrip('/')}/v1/chat/completions",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            try:
                data = response.json()
                reply_preview = ""
                try:
                    reply_preview = (
                        data.get("choices", [{}])[0]
                        .get("message", {})
                        .get("content", "")
                        .replace("\n", " ")
                    )[:160]
                except Exception:
                    reply_preview = ""
                logger.info(
                    "OpenClaw response comment_id=%s username=%s session_key=%s reply=%r",
                    event.comment_id,
                    event.actor.username,
                    event.session_key,
                    reply_preview,
                )
                return data
            except Exception:
                return {"forwarded": True, "status_code": response.status_code}

    def parse_dm_events(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for entry in payload.get("entry", []):
            for messaging in entry.get("messaging", []):
                # 只处理真实消息，忽略已读回执、reaction 等
                if "message" not in messaging:
                    continue
                msg = messaging["message"]
                # 忽略 echo（自己发出去的消息）
                if msg.get("is_echo"):
                    continue
                events.append(messaging)
        return events

    def normalize_dm_event(self, messaging: dict[str, Any]) -> NormalizedInstagramDMEvent:
        sender_id = str(messaging.get("sender", {}).get("id", ""))
        recipient_id = str(messaging.get("recipient", {}).get("id", ""))
        msg = messaging.get("message", {})
        message_id = str(msg.get("mid", ""))
        text = str(msg.get("text", ""))
        moderation = self.moderate_comment(text)
        return NormalizedInstagramDMEvent(
            event_id=f"ig-dm:{message_id}",
            source="instagram",
            sender_id=sender_id,
            recipient_id=recipient_id,
            text=text,
            received_at=datetime.now(timezone.utc).isoformat(),
            session_key=f"{self.config.session_key_prefix}dm:{sender_id}",
            moderation=moderation,
            raw_value=messaging,
        )

    def _build_dm_openclaw_payload(self, event: NormalizedInstagramDMEvent) -> dict[str, Any]:
        user_message = (
            "You are handling an Instagram Direct Message (DM) event.\n"
            "Reply naturally and directly to the sender.\n\n"
            "BEGIN_INSTAGRAM_DM_EVENT\n"
            f"{json.dumps(event.model_dump(), ensure_ascii=False)}\n"
            "END_INSTAGRAM_DM_EVENT"
        )
        return {
            "model": self.config.openclaw_model,
            "messages": [{"role": "user", "content": user_message}],
        }

    def _process_dm_event(self, event: NormalizedInstagramDMEvent) -> dict[str, Any]:
        logger.info(
            "Instagram DM received event_id=%s sender_id=%s text=%r",
            event.event_id,
            event.sender_id,
            event.text[:200],
        )

        if self.store.has_processed(event.event_id):
            return {"event_id": event.event_id, "accepted": False, "reasons": ["duplicate_event"]}

        # 先标记，防止并发轮询重复处理同一条消息
        self.store.mark_processed(event.event_id)

        if not event.moderation.allowed:
            logger.info("Instagram DM dropped moderation reasons=%s", event.moderation.reasons)
            return {"event_id": event.event_id, "accepted": False, "reasons": event.moderation.reasons}

        result: dict[str, Any] = {
            "event_id": event.event_id,
            "sender_id": event.sender_id,
            "accepted": True,
        }

        if self.config.enable_auto_forward:
            payload = self._build_dm_openclaw_payload(event)
            headers = {
                "Authorization": f"Bearer {self.config.openclaw_gateway_token}",
                "Content-Type": "application/json",
                "x-openclaw-agent-id": self.config.openclaw_agent_id,
                "x-openclaw-session-key": event.session_key,
            }
            try:
                with httpx.Client(timeout=30.0) as client:
                    response = client.post(
                        f"{self.config.openclaw_base_url.rstrip('/')}/v1/chat/completions",
                        headers=headers,
                        json=payload,
                    )
                    response.raise_for_status()
                    forward_data = response.json()
                result["forward"] = forward_data
                reply_text = self._extract_openclaw_reply(forward_data)
                result["reply_text"] = reply_text

                if reply_text and self.config.enable_dm_reply:
                    try:
                        with InstagramClient() as client:
                            send_result = client.send_dm(
                                recipient_id=event.sender_id,
                                message=reply_text[:1000],
                            )
                        result["send_dm"] = send_result
                        logger.info(
                            "Instagram DM reply sent sender_id=%s result=%s",
                            event.sender_id,
                            send_result,
                        )
                    except InstagramAPIError as exc:
                        result["send_dm"] = {"sent": False, "error": exc.message}
                        logger.exception("Instagram DM reply failed sender_id=%s", event.sender_id)
            except Exception as exc:
                result["forward"] = {"forwarded": False, "error": str(exc)}
                logger.exception("Instagram DM forward to openclaw failed event_id=%s", event.event_id)

        return result

    def handle_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        logger.info("Instagram webhook payload: %s", json.dumps(payload, ensure_ascii=False)[:2000])
        comment_values = self.parse_comment_events(payload)
        dm_events_raw = self.parse_dm_events(payload)
        results: list[dict[str, Any]] = []

        for value in comment_values:
            event = self.normalize_comment_event(value)
            results.append(self._process_event(event))

        for messaging in dm_events_raw:
            event = self.normalize_dm_event(messaging)
            results.append(self._process_dm_event(event))

        return {
            "ok": True,
            "received": len(comment_values) + len(dm_events_raw),
            "processed": len(results),
            "results": results,
        }

    def poll_recent_comments(
        self,
        *,
        media_limit: int | None = None,
        comments_per_media: int | None = None,
    ) -> dict[str, Any]:
        media_limit = media_limit or self.config.comment_poll_media_limit
        comments_per_media = comments_per_media or self.config.comment_poll_comments_per_media
        logger.info(
            "Polling Instagram comments media_limit=%s comments_per_media=%s",
            media_limit,
            comments_per_media,
        )

        try:
            polled_values = self._fetch_recent_comment_values(
                media_limit=media_limit,
                comments_per_media=comments_per_media,
            )
        except InstagramAPIError:
            logger.exception("Instagram comment polling failed while fetching media/comments")
            raise
        results: list[dict[str, Any]] = []
        for value in polled_values:
            try:
                event = self.normalize_comment_event(value)
                results.append(self._process_event(event))
            except Exception as exc:
                logger.exception("Failed to process polled Instagram comment value=%s", value)
                results.append(
                    {
                        "comment_id": str(value.get("id", "")),
                        "username": str((value.get("from") or {}).get("username", "unknown")),
                        "accepted": False,
                        "reasons": [f"poll_processing_error:{exc}"],
                    }
                )

        accepted_count = sum(1 for result in results if result.get("accepted"))
        return {
            "ok": True,
            "source": "poll",
            "received": len(polled_values),
            "processed": len(results),
            "accepted": accepted_count,
            "results": results,
        }

    def poll_recent_dms(
        self,
        *,
        conversations_limit: int | None = None,
        messages_per_conversation: int | None = None,
    ) -> dict[str, Any]:
        conversations_limit = conversations_limit or self.config.dm_poll_conversations_limit
        messages_per_conversation = messages_per_conversation or self.config.dm_poll_messages_per_conversation
        logger.info(
            "Polling Instagram DMs conversations_limit=%s messages_per_conversation=%s",
            conversations_limit,
            messages_per_conversation,
        )

        results: list[dict[str, Any]] = []
        try:
            with InstagramClient() as client:
                own_id = client.business_account_id
                conversations = client.get_conversations(limit=conversations_limit)
                for conv in conversations:
                    messages = client.get_conversation_messages(
                        conversation_id=conv.id,
                        limit=messages_per_conversation,
                    )
                    for msg in messages:
                        # 跳过自己发的消息
                        if msg.from_id == own_id:
                            continue
                        event = NormalizedInstagramDMEvent(
                            event_id=f"ig-dm:{msg.id}",
                            source="instagram",
                            sender_id=msg.from_id,
                            recipient_id=own_id,
                            text=msg.message or "",
                            received_at=msg.created_time.isoformat(),
                            session_key=f"{self.config.session_key_prefix}dm:{msg.from_id}",
                            moderation=self.moderate_comment(msg.message or ""),
                            raw_value=msg.model_dump(mode="json"),
                        )
                        try:
                            results.append(self._process_dm_event(event))
                        except Exception as exc:
                            logger.exception("Failed to process polled DM event_id=%s", event.event_id)
                            results.append({
                                "event_id": event.event_id,
                                "accepted": False,
                                "reasons": [f"poll_processing_error:{exc}"],
                            })
        except InstagramAPIError:
            logger.exception("Instagram DM polling failed")
            raise

        accepted_count = sum(1 for r in results if r.get("accepted"))
        return {
            "ok": True,
            "source": "dm_poll",
            "received": len(results),
            "accepted": accepted_count,
            "results": results,
        }
