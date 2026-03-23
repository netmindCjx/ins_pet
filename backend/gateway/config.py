import os
from dataclasses import dataclass
from pathlib import Path


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(slots=True)
class GatewayConfig:
    verify_token: str
    app_secret: str
    openclaw_base_url: str
    openclaw_gateway_token: str
    openclaw_model: str
    openclaw_agent_id: str
    session_key_prefix: str
    moderation_blocklist: list[str]
    moderation_max_length: int
    rate_limit_count: int
    rate_limit_window_seconds: int
    state_dir: Path
    openclaw_workspace_dir: Path
    enable_signature_verification: bool
    enable_auto_forward: bool
    enable_comment_reply_publish: bool
    enable_comment_polling: bool
    comment_poll_interval_seconds: int
    comment_poll_media_limit: int
    comment_poll_comments_per_media: int
    enable_dm_reply: bool
    enable_dm_polling: bool
    dm_poll_interval_seconds: int
    dm_poll_conversations_limit: int
    dm_poll_messages_per_conversation: int
    enable_post_actions: bool
    post_action_cooldown_seconds: int
    public_base_url: str
    generated_assets_dir: Path
    post_action_model: str
    post_action_image_model: str
    post_action_image_api_url: str
    post_action_image_api_key: str
    post_action_image_poll_interval_seconds: int
    post_action_image_timeout_seconds: int
    post_action_image_style: str
    post_action_image_lora_url: str
    post_action_image_lora_scale: float
    post_action_image_reference_url: str
    post_action_image_reference_scale: float

    @classmethod
    def from_env(cls) -> "GatewayConfig":
        state_dir = Path(
            os.getenv("GATEWAY_STATE_DIR", Path(__file__).resolve().parents[1] / "data" / "gateway")
        )
        generated_assets_dir = Path(
            os.getenv(
                "INSTAGRAM_GENERATED_ASSETS_DIR",
                Path(__file__).resolve().parents[1] / "data" / "generated",
            )
        )
        return cls(
            verify_token=os.getenv("INSTAGRAM_WEBHOOK_VERIFY_TOKEN", "my_verify_token_123"),
            app_secret=os.getenv("FACEBOOK_APP_SECRET", ""),
            openclaw_base_url=os.getenv("OPENCLAW_BASE_URL", "http://127.0.0.1:18789"),
            openclaw_gateway_token=os.getenv("OPENCLAW_GATEWAY_TOKEN", ""),
            openclaw_model=os.getenv("OPENCLAW_MODEL", "openclaw"),
            openclaw_agent_id=os.getenv("OPENCLAW_AGENT_ID", "main"),
            session_key_prefix=os.getenv("OPENCLAW_SESSION_KEY_PREFIX", "instagram:user:"),
            moderation_blocklist=_split_csv(
                os.getenv("INSTAGRAM_MODERATION_BLOCKLIST", "spam,scam,bitcoin,色情,博彩,加密货币")
            ),
            moderation_max_length=int(os.getenv("INSTAGRAM_MODERATION_MAX_LENGTH", "500")),
            rate_limit_count=int(os.getenv("INSTAGRAM_RATE_LIMIT_COUNT", "6")),
            rate_limit_window_seconds=int(os.getenv("INSTAGRAM_RATE_LIMIT_WINDOW_SECONDS", "300")),
            state_dir=state_dir,
            openclaw_workspace_dir=Path(
                os.getenv("OPENCLAW_WORKSPACE_DIR", str(Path.home() / ".openclaw" / "workspace"))
            ),
            enable_signature_verification=os.getenv("INSTAGRAM_VERIFY_SIGNATURE", "true").lower() != "false",
            enable_auto_forward=os.getenv("INSTAGRAM_ENABLE_AUTO_FORWARD", "true").lower() != "false",
            enable_comment_reply_publish=os.getenv("INSTAGRAM_ENABLE_COMMENT_REPLY_PUBLISH", "true").lower() != "false",
            enable_comment_polling=os.getenv("INSTAGRAM_ENABLE_COMMENT_POLLING", "true").lower() != "false",
            comment_poll_interval_seconds=int(os.getenv("INSTAGRAM_COMMENT_POLL_INTERVAL_SECONDS", "3600")),
            comment_poll_media_limit=int(os.getenv("INSTAGRAM_COMMENT_POLL_MEDIA_LIMIT", "5")),
            comment_poll_comments_per_media=int(os.getenv("INSTAGRAM_COMMENT_POLL_COMMENTS_PER_MEDIA", "10")),
            enable_dm_reply=os.getenv("INSTAGRAM_ENABLE_DM_REPLY", "true").lower() != "false",
            enable_dm_polling=os.getenv("INSTAGRAM_ENABLE_DM_POLLING", "true").lower() != "false",
            dm_poll_interval_seconds=int(os.getenv("INSTAGRAM_DM_POLL_INTERVAL_SECONDS", "60")),
            dm_poll_conversations_limit=int(os.getenv("INSTAGRAM_DM_POLL_CONVERSATIONS_LIMIT", "20")),
            dm_poll_messages_per_conversation=int(os.getenv("INSTAGRAM_DM_POLL_MESSAGES_PER_CONVERSATION", "10")),
            enable_post_actions=os.getenv("INSTAGRAM_ENABLE_POST_ACTIONS", "true").lower() != "false",
            post_action_cooldown_seconds=int(os.getenv("INSTAGRAM_POST_ACTION_COOLDOWN_SECONDS", "21600")),
            public_base_url=os.getenv("PUBLIC_BASE_URL", "").rstrip("/"),
            generated_assets_dir=generated_assets_dir,
            post_action_model=os.getenv("INSTAGRAM_POST_ACTION_MODEL", "gpt-4o-mini"),
            post_action_image_model=os.getenv("INSTAGRAM_POST_ACTION_IMAGE_MODEL", "Qwen/qwen-image"),
            post_action_image_api_url=os.getenv("INSTAGRAM_POST_ACTION_IMAGE_API_URL", "https://api.netmind.ai/v1/generation"),
            post_action_image_api_key=os.getenv("INSTAGRAM_POST_ACTION_IMAGE_API_KEY", ""),
            post_action_image_poll_interval_seconds=int(os.getenv("INSTAGRAM_POST_ACTION_IMAGE_POLL_INTERVAL_SECONDS", "3")),
            post_action_image_timeout_seconds=int(os.getenv("INSTAGRAM_POST_ACTION_IMAGE_TIMEOUT_SECONDS", "180")),
            post_action_image_style=os.getenv("INSTAGRAM_POST_ACTION_IMAGE_STYLE", ""),
            post_action_image_lora_url=os.getenv("INSTAGRAM_POST_ACTION_IMAGE_LORA_URL", ""),
            post_action_image_lora_scale=float(os.getenv("INSTAGRAM_POST_ACTION_IMAGE_LORA_SCALE", "0.8")),
            post_action_image_reference_url=os.getenv("INSTAGRAM_POST_ACTION_IMAGE_REFERENCE_URL", ""),
            post_action_image_reference_scale=float(os.getenv("INSTAGRAM_POST_ACTION_IMAGE_REFERENCE_SCALE", "0.7")),
        )
