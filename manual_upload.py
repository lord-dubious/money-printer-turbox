#!/usr/bin/env python3
"""
Manual upload script for videos that failed automatic upload
Usage: python3 manual_upload.py [video_id]
If no video_id provided, shows list of pending videos
"""

import sys
import os
import json

sys.path.insert(0, "/home/violet/workspace/MoneyPrinterV2/src")
os.chdir("/home/violet/workspace/MoneyPrinterV2")
os.environ["DISPLAY"] = ":99"

# Fix for Pillow
from PIL import Image

if not hasattr(Image, "ANTIALIAS"):
    lanczos = getattr(getattr(Image, "Resampling", Image), "LANCZOS", None)
    if lanczos is not None:
        setattr(Image, "ANTIALIAS", lanczos)

from src.classes.YouTube import YouTube
from src.cache import get_accounts, get_video_metadata_path, upsert_video_metadata
from src.status import success, info, error


def show_pending_videos():
    """Show all videos with pending or failed upload status"""
    metadata_file = get_video_metadata_path()

    if not os.path.exists(metadata_file):
        print("No video metadata found. Run auto_upload.py first.")
        return None

    with open(metadata_file, "r") as f:
        all_metadata = json.load(f)

    pending = [
        m for m in all_metadata if m.get("upload_status") in ["pending", "failed"]
    ]

    if not pending:
        print("No pending videos to upload!")
        return None

    print("\n📹 PENDING VIDEOS:\n")
    for i, meta in enumerate(pending, 1):
        print(f"{i}. {meta['title'][:60]}...")
        print(f"   Mood: {meta.get('theme') or meta.get('mood', 'unknown')}")
        print(f"   Status: {meta['upload_status']}")
        print(f"   Video: {meta['video_path']}")
        print(f"   Created: {meta['timestamp'][:10]}")
        print()

    return pending


def upload_video(metadata):
    """Upload a single video using saved metadata"""
    print(f"\n📤 Uploading: {metadata['title'][:60]}...")
    print(f"   Video file: {metadata['video_path']}")

    if not os.path.exists(metadata["video_path"]):
        error(f"Video file not found: {metadata['video_path']}")
        return False

    # Initialize YouTube
    print("\n[1/2] Initializing YouTube...")
    account = resolve_account(metadata)
    youtube = YouTube(
        account_uuid=account["id"],
        account_nickname=account["nickname"],
        fp_profile_path=account["firefox_profile"],
        niche=metadata.get("niche")
        or metadata.get("theme")
        or metadata.get("mood", "emotional storytelling"),
        language=metadata.get("language") or account.get("language", "English"),
    )

    # Set metadata
    print("[2/2] Setting metadata...")
    youtube.subject = metadata["subject"]
    youtube.script = metadata["script"]
    youtube.metadata = {
        "title": metadata["title"],
        "description": metadata["description"],
    }
    youtube.video_path = metadata["video_path"]

    print(f"   ✓ Title: {metadata['title'][:60]}...")

    # Upload
    print("\n[3/3] Uploading to YouTube...")
    success_upload = youtube.upload_video()

    if success_upload:
        print("\n✅ Upload successful!")
        upload_url = str(getattr(youtube, "uploaded_video_url", "")).strip()
        if upload_url:
            print(f"🎉 URL: {upload_url}")
            update_status(metadata, "success", upload_url)
        else:
            print("⚠️  Upload completed but the public URL could not be verified.")
            update_status(metadata, "uploaded_url_pending", "")
    else:
        print("\n⚠️  Upload failed. Check YouTube Studio.")
        update_status(metadata, "failed", "")

    try:
        youtube.browser.quit()
    except:
        pass

    return success_upload


def resolve_account(metadata):
    account_id = metadata.get("account_uuid", "")
    accounts = get_accounts("youtube")

    if account_id:
        for account in accounts:
            if account.get("id") == account_id:
                return account

    if accounts:
        return accounts[0]

    raise RuntimeError("No YouTube account found in cache for manual upload.")


def update_status(metadata, status, upload_url):
    """Update upload status in metadata file"""
    updated_metadata = dict(metadata)
    updated_metadata["upload_status"] = status
    updated_metadata["uploaded_video_url"] = upload_url
    upsert_video_metadata(updated_metadata)


def main():
    print("=" * 60)
    print("📤 MANUAL VIDEO UPLOAD TOOL")
    print("=" * 60)

    pending = show_pending_videos()

    if not pending:
        return 0

    if len(sys.argv) > 1:
        # Upload specific video by index
        try:
            index = int(sys.argv[1]) - 1
            if 0 <= index < len(pending):
                upload_video(pending[index])
            else:
                error(f"Invalid selection. Choose 1-{len(pending)}")
                return 1
        except ValueError:
            error("Please provide a number (e.g., python3 manual_upload.py 1)")
            return 1
    else:
        # Interactive mode
        print("Enter video number to upload (or 'all' to upload all pending):")
        choice = input("> ").strip()

        if choice.lower() == "all":
            for meta in pending:
                upload_video(meta)
                print("\n" + "=" * 60 + "\n")
        else:
            try:
                index = int(choice) - 1
                if 0 <= index < len(pending):
                    upload_video(pending[index])
                else:
                    error(f"Invalid selection. Choose 1-{len(pending)}")
                    return 1
            except ValueError:
                error("Please enter a number or 'all'")
                return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
