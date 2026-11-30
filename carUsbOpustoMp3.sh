#!/usr/bin/env bash

# Convert all .opus files in the current directory to .mp3
for file in *.opus; do
    # Handle cases where no .opus files exist
    [ -e "$file" ] || { echo "No .opus files found."; exit 0; }

    # Extract base filename without extension
    output="${file%.opus}.mp3"

    echo "Converting: $file -> $output"

    # Convert audio using high-quality VBR (~190-250 kbps)
    if ffmpeg -i "$file" -c:a libmp3lame -q:a 2 "$output" -loglevel error; then
        echo "Conversion successful. Removing original: $file"
        rm "$file"
    else
        echo "Error converting $file. Original kept." >&2
    fi
done