"""
一键获取 Instagram 永久 Page Access Token。

用法:
    cd backend
    uv run get_instagram_token.py
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

sys.path.insert(0, str(Path(__file__).parent))
from learn_agent.tool.instagram_client import InstagramClient, InstagramAPIError


def main():
    client = InstagramClient()

    short_token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
    if not short_token:
        print("❌ .env 里没有 INSTAGRAM_ACCESS_TOKEN")
        return

    print("=== Step 1: 换取 60 天 Long-lived Token ===")
    try:
        result = client.exchange_long_lived_token(short_token)
        long_token = result["access_token"]
        expires_in = result.get("expires_in")
        days = f"{int(expires_in) // 86400} 天" if expires_in else "未知"
        print(f"✅ 成功，有效期: {days}")
        print(f"   Long-lived token: {long_token[:40]}...")
    except InstagramAPIError as e:
        print(f"❌ 失败: {e.message}")
        return

    print("\n=== Step 2: 获取永久 Page Access Token ===")
    try:
        pages = client.get_page_tokens(long_token)
        if not pages:
            print("❌ 没有找到关联的 Facebook Page")
            return

        for page in pages:
            ig = page.get("instagram_business_account")
            print(f"\n📄 Page: {page['name']} (ID: {page['id']})")
            if ig:
                print(f"   Instagram Business Account ID: {ig['id']}")
            print(f"   ✅ 永久 Page Token: {page['access_token'][:40]}...")
            print(f"\n   → 把下面这行更新到 .env:")
            print(f"   INSTAGRAM_ACCESS_TOKEN={page['access_token']}")
            if ig:
                print(f"   INSTAGRAM_BUSINESS_ACCOUNT_ID={ig['id']}")

    except InstagramAPIError as e:
        print(f"❌ 失败: {e.message}")


if __name__ == "__main__":
    main()
