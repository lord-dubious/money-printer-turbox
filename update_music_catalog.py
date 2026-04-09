#!/usr/bin/env python3
"""
Update music catalog to include new weird and trippy tracks
"""

import os
import json

base_dir = "/home/violet/workspace/MoneyPrinterV2/Songs"


def scan_music_directory():
    """Scan Songs directory and all subdirectories for music files"""
    tracks = []

    for root, dirs, files in os.walk(base_dir):
        for file in files:
            if file.lower().endswith((".mp3", ".wav", ".m4a", ".aac", ".ogg")):
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, base_dir)

                # Determine mood from directory
                mood = os.path.basename(os.path.dirname(rel_path))
                if mood == "." or mood == "Songs":
                    mood = "neutral"

                track = {
                    "name": os.path.splitext(file)[0],
                    "file": rel_path,
                    "mood": mood,
                    "path": full_path,
                }
                tracks.append(track)

    return tracks


# Scan and update catalog
tracks = scan_music_directory()

catalog = {
    "tracks": tracks,
    "version": 2,
    "source": "directory_scan",
    "moods": {
        "sad": "Melancholy emotional music",
        "hopeful": "Uplifting positive music",
        "dramatic": "Intense suspenseful music",
        "peaceful": "Calm serene music",
        "neutral": "General background music",
        "weird": "Uncanny creepy atmospheric",
        "trippy": "Psychedelic dreamy ambient",
    },
}

# Save catalog
catalog_path = os.path.join(base_dir, "catalog.json")
with open(catalog_path, "w") as f:
    json.dump(catalog, f, indent=2)

print("✅ Music catalog updated!")
print(f"   Total tracks: {len(tracks)}")
print("\nBy mood:")
for mood in ["sad", "hopeful", "dramatic", "peaceful", "neutral", "weird", "trippy"]:
    count = len([t for t in tracks if t["mood"] == mood])
    if count > 0:
        print(f"   {mood}: {count} tracks")
