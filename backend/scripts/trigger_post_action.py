import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway.config import GatewayConfig
from gateway.models import Actor, MediaRef, ModerationDecision, NormalizedInstagramCommentEvent
from gateway.post_actions import InstagramPostActionService
from gateway.workspace_memory import WorkspaceMemoryManager


def build_event(comment: str, username: str, media_id: str) -> NormalizedInstagramCommentEvent:
    now = datetime.now(timezone.utc).isoformat()
    return NormalizedInstagramCommentEvent(
        event_id=f"manual-post-action:{int(datetime.now().timestamp())}",
        source="instagram",
        comment_id=f"manual-comment-{int(datetime.now().timestamp())}",
        parent_comment_id=None,
        text=comment,
        actor=Actor(username=username),
        media=MediaRef(media_id=media_id),
        received_at=now,
        session_key=f"instagram:user:{username}",
        moderation=ModerationDecision(allowed=True, reasons=[]),
        raw_value={"manual": True, "comment": comment, "username": username, "media_id": media_id},
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Trigger Instagram post generation/publishing manually for debugging.",
    )
    parser.add_argument("--comment", default="Make a cinematic cold-face poster and publish it as a post.")
    parser.add_argument("--reply-text", default="A visual post is justified here.")
    parser.add_argument("--username", default="manual_tester")
    parser.add_argument("--media-id", default="manual-media")
    parser.add_argument("--force-caption", default="")
    parser.add_argument("--force-image-prompt", default="")
    args = parser.parse_args()

    load_dotenv()
    config = GatewayConfig.from_env()
    service = InstagramPostActionService(config)
    workspace_memory = WorkspaceMemoryManager(config.openclaw_workspace_dir)
    workspace_memory.ensure_base_files()

    if args.force_caption and args.force_image_prompt:
        image_path = service.generate_post_image(args.force_image_prompt)
        publish = service.publish_post(image_path=image_path, caption=args.force_caption)
        result = {
            "mode": "forced_publish",
            "image_path": str(image_path),
            "publish": publish,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    event = build_event(args.comment, args.username, args.media_id)
    soul_state = workspace_memory.soul_state_file.read_text(encoding="utf-8")
    memory_text = workspace_memory.memory_file.read_text(encoding="utf-8")
    plan = service.decide_post_action(
        event=event,
        reply_text=args.reply_text,
        soul_state=soul_state,
        memory_text=memory_text,
    )

    result = {
        "mode": "decision_then_publish",
        "plan": {
            "should_post": plan.should_post,
            "reason": plan.reason,
            "caption": plan.caption,
            "image_prompt": plan.image_prompt,
        },
    }

    if plan.should_post:
        image_path = service.generate_post_image(plan.image_prompt)
        publish = service.publish_post(image_path=image_path, caption=plan.caption[:2200])
        result["image_path"] = str(image_path)
        result["publish"] = publish

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
