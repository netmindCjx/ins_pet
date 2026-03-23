import json
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    load_dotenv()
    api_url = os.getenv("INSTAGRAM_POST_ACTION_IMAGE_API_URL", "https://api.netmind.ai/v1/generation").rstrip("/")
    api_key = os.getenv("INSTAGRAM_POST_ACTION_IMAGE_API_KEY", "")
    model = os.getenv("INSTAGRAM_POST_ACTION_IMAGE_MODEL", "Qwen/qwen-image")
    poll_interval = int(os.getenv("INSTAGRAM_POST_ACTION_IMAGE_POLL_INTERVAL_SECONDS", "3"))
    timeout_seconds = int(os.getenv("INSTAGRAM_POST_ACTION_IMAGE_TIMEOUT_SECONDS", "180"))
    prompt = os.getenv(
        "IMAGE_BENCHMARK_PROMPT",
        "A cinematic cold-faced lobster idol poster, monochrome lighting, sharp gaze, high-fashion editorial composition, square instagram poster",
    )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "config": {
            "prompt": prompt,
            "image_size": "square",
            "num_inference_steps": 30,
            "guidance_scale": 2.5,
            "num_images": 1,
            "enable_safety_checker": True,
            "output_format": "png",
            "acceleration": "none",
        },
    }

    start = time.perf_counter()
    print(f"[start] model={model}")
    print(f"[prompt] {prompt}")
    response = httpx.post(api_url, headers=headers, json=payload, timeout=120.0)
    print(f"[submit] status_code={response.status_code}")
    response.raise_for_status()
    job = response.json()
    generation_id = job.get("id")
    print(f"[job] id={generation_id}")
    print(f"[job] initial={json.dumps(job, ensure_ascii=False)}")

    if not generation_id:
        raise RuntimeError("Generation response missing id")

    status_url = f"{api_url}/{generation_id}"
    deadline = start + timeout_seconds
    attempt = 0

    while True:
        attempt += 1
        now = time.perf_counter()
        if now >= deadline:
            print(f"[timeout] seconds={timeout_seconds} id={generation_id}")
            raise TimeoutError(f"Generation timed out: {generation_id}")

        status_response = httpx.get(status_url, headers=headers, timeout=120.0)
        status_response.raise_for_status()
        body = status_response.json()
        status = body.get("status")
        elapsed = now - start
        print(f"[poll #{attempt}] elapsed={elapsed:.1f}s status={status}")
        if status == "completed":
            print(f"[done] total_elapsed={elapsed:.1f}s")
            print(json.dumps(body, ensure_ascii=False, indent=2))
            return
        if status in {"failed", "cancelled"}:
            print(f"[failed] total_elapsed={elapsed:.1f}s")
            print(json.dumps(body, ensure_ascii=False, indent=2))
            raise RuntimeError(f"Generation ended with status={status}")

        time.sleep(poll_interval)


if __name__ == "__main__":
    main()
