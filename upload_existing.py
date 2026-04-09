#!/usr/bin/env python3
"""
Upload existing video with proper metadata
Usage: python3 upload_existing.py <video_path>
"""

import sys
import os

sys.path.insert(0, "/home/violet/workspace/MoneyPrinterV2/src")
os.chdir("/home/violet/workspace/MoneyPrinterV2")
os.environ["DISPLAY"] = ":99"

# Fix for Pillow
from PIL import Image

if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.LANCZOS

from src.classes.YouTube import YouTube
from src.status import success, info, error


def main():
    video_path = "/home/violet/workspace/MoneyPrinterV2/.mp/c1cb89ba-afb9-4f6e-9457-5ef9669f67c9.mp4"

    if not os.path.exists(video_path):
        error(f"Video not found: {video_path}")
        return 1

    print("=" * 60)
    print("📤 UPLOADING EXISTING VIDEO")
    print("=" * 60)
    print(f"Video: {video_path}")

    # Initialize YouTube
    print("\n[1/3] Initializing YouTube...")
    youtube = YouTube(
        account_uuid="391e4e38-09fe-4bc5-8849-30685a6222fd",
        account_nickname="@LastSignalEmotional",
        fp_profile_path="/home/violet/.mozilla/firefox/4p5mseaz.default",
        niche="simple life wisdom - elderly people sharing life lessons",
        language="English",
    )

    # Set the video metadata manually
    print("\n[2/3] Setting metadata...")
    youtube.subject = "Four 90-year-old friends meet at a Nebraska diner for 70 years sharing life lessons from farming, loss, and watching their railroad town change"
    youtube.script = """The corner booth creaks as four gnarled hands wrap around ceramic mugs that have survived seven decades of coffee refills. They've sat here since 1954, back when the railroad still ran through town and their futures stretched ahead like the Nebraska horizon.

The scarred knuckles tell stories the mouth never could. Margaret's thumb traces a jagged white line where a thresher caught her in '62. She never told anyone she was pregnant when it happened. Lost the baby. Kept farming.

"People think wisdom is knowing the answers," says Earl, the youngest at 89. "It's knowing which questions are worth asking."

They've buried three spouses between them. Outlived the railroad. Watched the town shrink from 2,000 souls to 400. The diner's the only place that stayed open.

"Remember when we'd solve the world's problems by noon?" Helen asks, pouring sugar with arthritic precision. One spoonful. Always one. Rationing sweetness like they learned to ration everything else.

They don't talk about the fear. The doctors. The children who moved to cities and forgot to call. Instead, they discuss weather patterns like scripture, debate whether the old oak outside will outlast them all.

"The secret," says Frank, who hasn't spoken in twenty minutes, "is showing up. Even when you don't feel like it. Especially then."

The waitress refills their cups. She's forty. To her, they're ancient mysteries. To each other, they're proof that some things outlast time, progress, and even memory itself.

The coffee tastes like earth and endurance. Like knowing exactly who you are when everything else falls away."""

    youtube.metadata = {
        "title": "4 Friends, 90, Share 80 Years of Life Lessons at Nebraska Diner",
        "description": """Four friends have met at the same diner booth for 70 years. What they've learned about life, loss, and lasting friendship will stay with you.

📖 Full Story:
The corner booth creaks as four gnarled hands wrap around ceramic mugs that have survived seven decades of coffee refills. They've sat here since 1954, back when the railroad still ran through town and their futures stretched ahead like the Nebraska horizon.

The scarred knuckles tell stories the mouth never could. Margaret's thumb traces a jagged white line where a thresher caught her in '62. She never told anyone she was pregnant when it happened. Lost the baby. Kept farming.

"People think wisdom is knowing the answers," says Earl, the youngest at 89. "It's knowing which questions are worth asking."

They've buried three spouses between them. Outlived the railroad. Watched the town shrink from 2,000 souls to 400. The diner's the only place that stayed open.

"Remember when we'd solve the world's problems by noon?" Helen asks, pouring sugar with arthritic precision. One spoonful. Always one. Rationing sweetness like they learned to ration everything else.

They don't talk about the fear. The doctors. The children who moved to cities and forgot to call. Instead, they discuss weather patterns like scripture, debate whether the old oak outside will outlast them all.

"The secret," says Frank, who hasn't spoken in twenty minutes, "is showing up. Even when you don't feel like it. Especially then."

The waitress refills their cups. She's forty. To her, they're ancient mysteries. To each other, they're proof that some things outlast time, progress, and even memory itself.

The coffee tastes like earth and endurance. Like knowing exactly who you are when everything else falls away.

#StoryTime #LifeLessons #Friendship #Wisdom #ElderWisdom""",
    }

    # Set video path
    youtube.video_path = video_path

    print(f"   ✓ Title: {youtube.metadata['title']}")
    print(f"   ✓ Description set (with full story)")

    # Upload
    print("\n[3/3] Uploading to YouTube...")
    success_upload = youtube.upload_video()

    if success_upload:
        print("\n✅ Video uploaded successfully!")
        if hasattr(youtube, "uploaded_video_url"):
            print(f"\n🎉 Video URL: {youtube.uploaded_video_url}")
        print(
            "\nCheck your YouTube Studio - the video should now have proper title and description!"
        )
    else:
        print("\n⚠️  Upload may have issues. Check YouTube Studio to verify.")

    try:
        youtube.browser.quit()
    except:
        pass

    return 0 if success_upload else 1


if __name__ == "__main__":
    sys.exit(main())
