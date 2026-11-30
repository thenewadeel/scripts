#!/usr/bin/env python3
"""Report which audio files with a YouTube ID in the filename lack cover art."""

import argparse
import re
import sys
from pathlib import Path

from mutagen.id3 import ID3


def video_id(name):
    m = re.search(r'\[([A-Za-z0-9_-]{11})\]', name)
    if m:
        return m.group(1)
    m = re.search(r'(?:^|[-_])([A-Za-z0-9_-]{11})$', Path(name).stem)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('root', nargs='?', default='~/Music')
    ap.add_argument('--ext', default='mp3', help='extension to scan (default: mp3)')
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()
    files = [p for p in sorted(root.rglob(f'*.{args.ext}')) if video_id(p.name)]
    missing = []
    for path in files:
        try:
            covers = ID3(path).getall('APIC')
        except Exception:
            covers = []
        if not covers:
            missing.append(path)

    print(f'{args.ext.upper()}s with YouTube IDs: {len(files)} | '
          f'with cover art: {len(files) - len(missing)} | missing: {len(missing)}')
    for path in missing:
        print(' MISSING', path)
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
