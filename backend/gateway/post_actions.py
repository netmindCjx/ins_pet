import base64
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from openai import OpenAI

from .config import GatewayConfig
from .models import NormalizedInstagramCommentEvent
from learn_agent.tool.instagram_client import InstagramClient

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PostActionPlan:
    should_post: bool
    reason: str
    caption: str = ""
    image_prompt: str = ""


def _contains_visual_trigger(text: str) -> bool:
    lowered = text.lower()
    visual_keywords = [
        "show",
        "draw",
        "make",
        "create",
        "paint",
        "design",
        "poster",
        "meme",
        "visual",
        "image",
        "picture",
        "illustrate",
        "发图",
        "配图",
        "做图",
        "画",
        "生成",
        "做一个图",
        "海报",
        "图片",
        "表情包",
        "展示",
    ]
    return any(keyword in lowered for keyword in visual_keywords)


def _contains_strong_visual_trigger(text: str) -> bool:
    lowered = text.lower()
    strong_keywords = [
        "发个post",
        "发一张",
        "发出来",
        "做成",
        "做成图",
        "做成海报",
        "海报",
        "poster",
        "make a poster",
        "make it a post",
        "post it",
        "turn it into an image",
        "turn it into a poster",
        "generate an image",
        "visual reveal",
    ]
    return any(keyword in lowered for keyword in strong_keywords)


def _is_too_small_for_post(text: str) -> bool:
    lowered = text.strip().lower()
    if len(lowered) <= 6:
        return True
    if lowered in {"hi", "hii", "hiii", "hello", "hey", "ok", "no", "yes"}:
        return True
    return False


class InstagramPostActionService:
    def __init__(self, config: GatewayConfig):
        self.config = config
        self.client = OpenAI(
            api_key=os.getenv("OPENAI_API_KEY"),
            base_url=os.getenv("OPENAI_API_BASE_URL"),
        )
        self.generated_dir = config.generated_assets_dir / "posts"
        self.generated_dir.mkdir(parents=True, exist_ok=True)

    def decide_post_action(
        self,
        *,
        event: NormalizedInstagramCommentEvent,
        reply_text: str,
        soul_state: str,
        memory_text: str,
    ) -> PostActionPlan:
        if _is_too_small_for_post(event.text):
            return PostActionPlan(
                should_post=False,
                reason="comment_too_small_for_post",
            )

        if not _contains_visual_trigger(event.text):
            return PostActionPlan(
                should_post=False,
                reason="no_visual_trigger_in_comment",
            )

        strong_visual_trigger = _contains_strong_visual_trigger(event.text)

        system_prompt = (
            "You decide whether a public Instagram comment should inspire a new feed post.\n"
            "Be extremely conservative. Most comments should get only a text reply.\n"
            "Only say yes when the comment asks for, implies, or clearly benefits from a visual response "
            "that cannot be satisfied well by text alone.\n"
            "Never approve a post for greetings, emojis, generic praise, short banter, or simple questions.\n"
            "Approve only when there is a specific visual concept, meme, poster, scene, mood-board, or image-based action.\n"
            "If the request is already a strong, explicit visual ask, do not fall back to asking clarifying follow-up questions unless the request is unusably vague.\n"
            "Return strict JSON with keys should_post, reason, caption, image_prompt.\n"
            "If should_post is false, keep caption and image_prompt empty.\n"
            "caption should be concise and post-ready. image_prompt should describe one vivid square image."
        )
        user_prompt = {
            "comment": {
                "username": event.actor.username,
                "text": event.text,
                "media_id": event.media.media_id,
            },
            "reply_text": reply_text,
            "soul_state": soul_state[:2000],
            "memory": memory_text[:2000],
            "policy": {
                "default_action": "reply_only",
                "allow_post_only_for_visual_requests": True,
                "reject_small_talk": True,
                "reject_generic_praise": True,
                "strong_visual_trigger": strong_visual_trigger,
                "when_strong_visual_trigger": "prefer a visual post plan over follow-up questions",
            },
        }
        response = self.client.chat.completions.create(
            model=self.config.post_action_model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False)},
            ],
        )
        content = response.choices[0].message.content or "{}"
        data = json.loads(content)
        should_post = bool(data.get("should_post"))
        caption = str(data.get("caption", ""))
        image_prompt = str(data.get("image_prompt", ""))
        reason = str(data.get("reason", ""))
        if strong_visual_trigger and not should_post:
            fallback_prompt = {
                "comment": {
                    "username": event.actor.username,
                    "text": event.text,
                    "media_id": event.media.media_id,
                },
                "instruction": (
                    "The comment is an explicit visual/post request. Produce a concrete feed-post plan now. "
                    "Do not ask follow-up questions. Return strict JSON with should_post=true, reason, caption, image_prompt."
                ),
                "reply_text": reply_text,
                "soul_state": soul_state[:1500],
                "memory": memory_text[:1500],
            }
            fallback_response = self.client.chat.completions.create(
                model=self.config.post_action_model,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are creating a visual Instagram feed-post plan. "
                            "The user already made an explicit visual/post request. "
                            "Do not refuse and do not ask follow-up questions unless there is literally no usable visual concept. "
                            "Return strict JSON with should_post, reason, caption, image_prompt."
                        ),
                    },
                    {"role": "user", "content": json.dumps(fallback_prompt, ensure_ascii=False)},
                ],
            )
            fallback_data = json.loads(fallback_response.choices[0].message.content or "{}")
            should_post = bool(fallback_data.get("should_post"))
            caption = str(fallback_data.get("caption", ""))
            image_prompt = str(fallback_data.get("image_prompt", ""))
            reason = str(fallback_data.get("reason", "")) or reason
        if should_post and (not caption.strip() or not image_prompt.strip()):
            return PostActionPlan(
                should_post=False,
                reason="model_returned_incomplete_visual_plan",
            )
        return PostActionPlan(
            should_post=should_post,
            reason=reason,
            caption=caption,
            image_prompt=image_prompt,
        )

    def _extract_image_bytes(self, payload: dict[str, Any]) -> bytes:
        candidates = [
            payload.get("image_base64"),
            payload.get("b64_json"),
            payload.get("output", {}).get("image_base64") if isinstance(payload.get("output"), dict) else None,
        ]

        for item in payload.get("data", []) if isinstance(payload.get("data"), list) else []:
            if isinstance(item, dict):
                candidates.extend([item.get("b64_json"), item.get("image_base64")])

        for item in payload.get("images", []) if isinstance(payload.get("images"), list) else []:
            if isinstance(item, dict):
                candidates.extend([item.get("b64_json"), item.get("image_base64"), item.get("base64")])
            elif isinstance(item, str):
                candidates.append(item)

        for item in payload.get("artifacts", []) if isinstance(payload.get("artifacts"), list) else []:
            if isinstance(item, dict):
                candidates.extend([item.get("base64"), item.get("b64_json"), item.get("image_base64")])

        for candidate in candidates:
            if candidate:
                return base64.b64decode(candidate)

        url_candidates: list[str] = []
        for item in payload.get("data", []) if isinstance(payload.get("data"), list) else []:
            if isinstance(item, dict) and item.get("url"):
                url_candidates.append(item["url"])
        for item in payload.get("images", []) if isinstance(payload.get("images"), list) else []:
            if isinstance(item, dict) and item.get("url"):
                url_candidates.append(item["url"])
        output = payload.get("output")
        if isinstance(output, dict) and output.get("url"):
            url_candidates.append(output["url"])
        if isinstance(output, list):
            for item in output:
                if isinstance(item, str):
                    url_candidates.append(item)
                elif isinstance(item, dict) and item.get("url"):
                    url_candidates.append(item["url"])

        for url in url_candidates:
            response = httpx.get(url, timeout=60.0)
            response.raise_for_status()
            return response.content

        raise ValueError(f"Unsupported image generation response: {json.dumps(payload, ensure_ascii=False)[:500]}")

    def generate_post_image(self, image_prompt: str) -> Path:
        if self.config.post_action_image_style:
            image_prompt = f"{image_prompt}, {self.config.post_action_image_style}"
        config: dict[str, Any] = {
            "prompt": image_prompt,
            "image_size": "square",
            "num_inference_steps": 30,
            "guidance_scale": 2.5,
            "num_images": 1,
            "enable_safety_checker": True,
            "output_format": "png",
            "acceleration": "none",
        }
        if self.config.post_action_image_lora_url:
            config["loras"] = [
                {
                    "path": self.config.post_action_image_lora_url,
                    "scale": self.config.post_action_image_lora_scale,
                }
            ]
        if self.config.post_action_image_reference_url:
            config["image_url"] = self.config.post_action_image_reference_url
            config["image_strength"] = self.config.post_action_image_reference_scale
        payload = {
            "model": self.config.post_action_image_model,
            "config": config,
        }
        headers = {
            "Authorization": f"Bearer {self.config.post_action_image_api_key}",
            "Content-Type": "application/json",
        }
        response = httpx.post(
            self.config.post_action_image_api_url,
            headers=headers,
            json=payload,
            timeout=120.0,
        )
        response.raise_for_status()
        job = response.json()
        generation_id = job.get("id")
        if not generation_id:
            raise ValueError(f"NetMind generation response missing id: {json.dumps(job, ensure_ascii=False)[:500]}")
        logger.info("NetMind image generation started id=%s", generation_id)

        status_url = f"{self.config.post_action_image_api_url.rstrip('/')}/{generation_id}"
        final_payload = job
        max_attempts = max(
            1,
            self.config.post_action_image_timeout_seconds // self.config.post_action_image_poll_interval_seconds,
        )
        for _ in range(max_attempts):
            status_response = httpx.get(status_url, headers=headers, timeout=120.0)
            status_response.raise_for_status()
            final_payload = status_response.json()
            status = final_payload.get("status")
            logger.info("NetMind image generation status id=%s status=%s", generation_id, status)
            if status == "completed":
                break
            if status in {"failed", "cancelled"}:
                raise ValueError(f"NetMind generation failed: {json.dumps(final_payload, ensure_ascii=False)[:500]}")
            time.sleep(self.config.post_action_image_poll_interval_seconds)
        else:
            raise TimeoutError(f"NetMind generation timed out: {generation_id}")

        image_bytes = self._extract_image_bytes(final_payload.get("result", final_payload))
        output_path = self.generated_dir / f"{uuid.uuid4().hex}.png"
        output_path.write_bytes(image_bytes)
        return output_path

    def build_public_image_url(self, image_path: Path) -> str:
        relative = image_path.relative_to(self.config.generated_assets_dir)
        return f"{self.config.public_base_url}/generated/{relative.as_posix()}"

    def publish_post(self, *, image_path: Path, caption: str) -> dict[str, Any]:
        image_url = self.build_public_image_url(image_path)
        with InstagramClient() as client:
            result = client.publish_media(image_url=image_url, caption=caption)
        return {"image_url": image_url, **result}
