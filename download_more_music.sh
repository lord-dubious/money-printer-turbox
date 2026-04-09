#!/bin/bash
# Download more royalty-free music using wget/curl with proper headers

cd /home/violet/workspace/MoneyPrinterV2/Songs

# Function to download with proper headers
download_music() {
    local url=$1
    local output=$2
    echo "Downloading: $output"
    curl -sL "$url" \
        -H "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36" \
        -H "Accept: audio/webm,audio/ogg,audio/wav,audio/*;q=0.9,*/*;q=0.8" \
        --max-time 30 \
        -o "$output" 2>&1 | grep -v "^  %"
    
    if [ -f "$output" ] && [ -s "$output" ]; then
        size=$(du -h "$output" | cut -f1)
        echo "  ✓ Downloaded: $size"
        return 0
    else
        echo "  ✗ Failed"
        rm -f "$output"
        return 1
    fi
}

echo "🎵 Downloading additional music..."
echo ""

# Try alternative URLs from Pixabay
echo "📁 Trippy music:"
cd trippy

# Download ambient/psychedelic tracks
download_music "https://cdn.pixabay.com/download/audio/2022/10/14/audio_9939f792cb.mp3" "ambient_drone.mp3"
download_music "https://cdn.pixabay.com/download/audio/2021/11/25/audio_cb0b7c6be3.mp3" "floating.mp3"
download_music "https://cdn.pixabay.com/download/audio/2022/04/27/audio_67bcf729cf.mp3" "space_ambient.mp3"

cd ..

echo ""
echo "📁 Weird music:"
cd weird

# Download creepy/uncanny tracks  
download_music "https://cdn.pixabay.com/download/audio/2022/10/25/audio_41cf35e67c.mp3" "dark_ambient.mp3"
download_music "https://cdn.pixabay.com/download/audio/2021/09/06/audio_0b1b6b5dc4.mp3" "eerie_atmosphere.mp3"
download_music "https://cdn.pixabay.com/download/audio/2022/01/18/audio_9839bbdd08.mp3" "unsettling.mp3"

cd ..

echo ""
echo "✅ Download complete!"
echo ""
echo "Music folders:"
ls -lh weird/ trippy/
