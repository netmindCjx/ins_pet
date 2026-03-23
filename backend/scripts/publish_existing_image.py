import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway.config import GatewayConfig
from gateway.post_actions import InstagramPostActionService


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish an existing local image to Instagram as a feed post.")
    parser.add_argument("--image-path", required=True, help="Absolute or relative path to an existing local image file.")
    parser.add_argument("--caption", default="Manual publish test.")
    args = parser.parse_args()

    load_dotenv()
    config = GatewayConfig.from_env()
    service = InstagramPostActionService(config)

    image_path = Path(args.image_path).expanduser()
    if not image_path.is_absolute():
        image_path = (ROOT / image_path).resolve()

    if not image_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    print(json.dumps({
        "stage": "start",
        "image_path": str(image_path),
        "public_url": service.build_public_image_url(image_path),
        "caption": args.caption,
    }, ensure_ascii=False, indent=2))

    result = service.publish_post(image_path=image_path, caption=args.caption)
    print(json.dumps({
        "stage": "publish_done",
        "result": result,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
