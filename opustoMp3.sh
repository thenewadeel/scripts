#!/usr/bin/env bash

# Use /tmp (RAM disk) as temporary working space
TMP_DIR="/tmp/opus_conv_$$"
mkdir -p "$TMP_DIR"

# Clean up temporary directory on script exit/abort
trap 'rm -rf "$TMP_DIR"' EXIT

for file in *.opus; do
    [ -e "$file" ] || { echo "No .opus files found."; exit 0; }

    base_name="${file%.opus}"
    mp3_file="${base_name}.mp3"

    echo "Processing: $file"

    # 1. Copy source file from USB to RAM disk (/tmp)
    cp "$file" "$TMP_DIR/" || { echo "Failed to copy $file to /tmp"; continue; }

    # 2. Convert directly inside /tmp
    if ffmpeg -i "$TMP_DIR/$file" -c:a libmp3lame -q:a 2 "$TMP_DIR/$mp3_file" -loglevel error; then
        
        # 3. Fork copy back to USB and delete original concurrently
        (
            cp "$TMP_DIR/$mp3_file" "./$mp3_file" && \
            rm -f "./$file" && \
            rm -f "$TMP_DIR/$file" "$TMP_DIR/$mp3_file"
        ) &

        echo "Converted $file -> $mp3_file (writing back to USB in background)..."
    else
        echo "Error converting $file. Original kept." >&2
        rm -f "$TMP_DIR/$file" "$TMP_DIR/$mp3_file"
    fi
done

# Wait for all background write-backs to finish before exiting
wait
echo "All conversions and USB write-backs completed!"