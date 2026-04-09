#!/usr/bin/env python3
"""
Download copyright-free music for weird and trippy moods
Uses Pixabay API (free) or suggests sources
"""

import os
import sys
import requests
import json

# Music sources for different moods
FREE_MUSIC_SOURCES = {
    "weird": [
        {
            "name": "creepy_atmosphere",
            "url": "https://cdn.pixabay.com/download/audio/2022/03/09/audio_9a7a7c6b08.mp3",
            "description": "Dark ambient horror atmosphere",
        },
        {
            "name": "unsettling_tension",
            "url": "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1804f2c085.mp3",
            "description": "Tense creepy background",
        },
        {
            "name": "liminal_space",
            "url": "https://cdn.pixabay.com/download/audio/2021/09/06/audio_0b1b6b5dc4.mp3",
            "description": "Ethereal unsettling ambient",
        },
    ],
    "trippy": [
        {
            "name": "psychedelic_dreams",
            "url": "https://cdn.pixabay.com/download/audio/2022/01/18/audio_d0a13f69d2.mp3",
            "description": "Dreamy psychedelic ambient",
        },
        {
            "name": "consciousness_flow",
            "url": "https://cdn.pixabay.com/download/audio/2022/03/15/audio_1b0eb2c5bc.mp3",
            "description": "Flowing ambient meditation",
        },
        {
            "name": "ethereal_dimensions",
            "url": "https://cdn.pixabay.com/download/audio/2022/02/07/audio_20d7c4b02a.mp3",
            "description": "Otherworldly ethereal atmosphere",
        },
    ],
}


def download_music(url, output_path):
    """Download music file from URL"""
    try:
        print(f"  Downloading: {os.path.basename(output_path)}")
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        response = requests.get(url, headers=headers, timeout=30, stream=True)
        response.raise_for_status()

        with open(output_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)

        return True
    except Exception as e:
        print(f"  ❌ Failed to download: {e}")
        return False


def main():
    print("🎵 Downloading Copyright-Free Music")
    print("=" * 50)

    base_dir = "/home/violet/workspace/MoneyPrinterV2/Songs"

    for mood, tracks in FREE_MUSIC_SOURCES.items():
        mood_dir = os.path.join(base_dir, mood)
        os.makedirs(mood_dir, exist_ok=True)

        print(f"\n📁 {mood.upper()} music:")
        downloaded = 0

        for track in tracks:
            output_path = os.path.join(mood_dir, f"{track['name']}.mp3")

            if os.path.exists(output_path):
                print(f"  ✓ {track['name']}.mp3 (already exists)")
                downloaded += 1
                continue

            if download_music(track["url"], output_path):
                print(f"  ✓ {track['name']}.mp3 - {track['description']}")
                downloaded += 1
            else:
                print(f"  ✗ {track['name']}.mp3 - download failed")

        print(f"  => {downloaded}/{len(tracks)} tracks ready")

    print("\n" + "=" * 50)
    print("✅ Music download complete!")
    print("\nAlternative free music sources:")
    print("  • YouTube Audio Library (youtube.com/audiolibrary)")
    print("  • Free Music Archive (freemusicarchive.org)")
    print("  • Incompetech (incompetech.com) - Kevin MacLeod")
    print("  • Pixabay Music (pixabay.com/music)")


if __name__ == "__main__":
    main()
