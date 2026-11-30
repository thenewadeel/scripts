#!/usr/bin/env python3
"""Embed YouTube thumbnails as front-cover art into audio files.

Video IDs are read from filenames, e.g.:
  Song Title [dQw4w9WgXcQ].mp3
  Song Title-dQw4w9WgXcQ.mp3   (IDs may start with '-' or '_')

Thumbnails are fetched from i.ytimg.com; if the video is gone, archived
thumbnails are looked up via the Internet Archive CDX API. Requires ffmpeg
(for image dimension checks), curl and mutagen.
"""

import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from mutagen.id3 import APIC, ID3
from mutagen.mp3 import MP3

KINDS = ('maxresdefault', 'sddefault', 'hqdefault', 'mqdefault')
AUDIO_EXTS = ('*.mp3',)


def video_id(name):
    m = re.search(r'\[([A-Za-z0-9_-]{11})\]', name)
    if m:
        return m.group(1)
    m = re.search(r'(?:^|[-_])([A-Za-z0-9_-]{11})$', Path(name).stem)
    return m.group(1) if m else None


def jpeg_size(path):
    r = subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'stream=width,height',
         '-of', 'csv=p=0', str(path)],
        capture_output=True, text=True, timeout=20,
    )
    if r.returncode != 0:
        return 0, 0
    try:
        w, h = r.stdout.strip().split(',')[:2]
        return int(w), int(h)
    except (ValueError, TypeError):
        return 0, 0


def valid_jpeg(path, min_w=320, min_h=180):
    if not path.exists() or path.read_bytes()[:3] != b'\xff\xd8\xff':
        return False
    w, h = jpeg_size(path)
    return w >= min_w and h >= min_h


def download(url, dest, timeout=90):
    r = subprocess.run(
        ['curl', '-fsSL', '--retry', '2', '--max-time', str(timeout),
         '-o', str(dest), url],
        capture_output=True, text=True, timeout=timeout + 15,
    )
    return r.returncode == 0


def fetch_direct(vid, dest):
    for kind in KINDS:
        url = f'https://i.ytimg.com/vi/{vid}/{kind}.jpg'
        if download(url, dest, timeout=25) and valid_jpeg(dest):
            return jpeg_size(dest)
        dest.unlink(missing_ok=True)
    return None


def fetch_archived(vid, dest):
    """Find the largest valid archived thumbnail for a deleted video."""
    cdx = ('https://web.archive.org/cdx/search/cdx'
           f'?url=i.ytimg.com/vi/{vid}/*&output=json'
           '&filter=statuscode:200&fl=timestamp,original&limit=20')
    r = subprocess.run(['curl', '-fsSL', '--max-time', '60', cdx],
                       capture_output=True, text=True, timeout=75)
    if r.returncode != 0:
        return None
    try:
        rows = json.loads(r.stdout)[1:]
    except (json.JSONDecodeError, IndexError):
        return None

    best, best_dims = None, None
    tmp = dest.with_name(dest.name + '.tmp')
    for ts, original in rows:
        url = f'https://web.archive.org/web/{ts}id_/{original}'
        tmp.unlink(missing_ok=True)
        if not download(url, tmp, timeout=60) or not valid_jpeg(tmp, 120, 90):
            continue
        dims = jpeg_size(tmp)
        if best_dims is None or dims[0] * dims[1] > best_dims[0] * best_dims[1]:
            best, best_dims = (ts, original), dims
    tmp.unlink(missing_ok=True)
    if best is None:
        return None
    ts, original = best
    dest.unlink(missing_ok=True)
    if not download(f'https://web.archive.org/web/{ts}id_/{original}', dest, timeout=90):
        return None
    return best_dims if valid_jpeg(dest, 120, 90) else None


def embed(path, vid, cache, force=False, use_archive=True):
    result = {'file': str(path), 'id': vid, 'status': None, 'detail': ''}
    try:
        tags = ID3(path)
        if tags.getall('APIC') and not force:
            result.update(status='skipped', detail='already has cover art')
            return result

        dest = cache / f'{vid}.jpg'
        dims = None
        if dest.exists() and valid_jpeg(dest, 120, 90):
            dims = jpeg_size(dest)
        if dims is None:
            dims = fetch_direct(vid, dest)
        if dims is None and use_archive:
            dims = fetch_archived(vid, dest)
        if dims is None:
            dest.unlink(missing_ok=True)
            result.update(status='failed', detail='no usable thumbnail found')
            return result

        before = round(MP3(path).info.length, 2)
        tags.delall('APIC')
        tags.add(APIC(encoding=3, mime='image/jpeg', type=3,
                      desc='Cover (front)', data=dest.read_bytes()))
        tags.save(path, v2_version=3)
        after = round(MP3(path).info.length, 2)
        covers = ID3(path).getall('APIC')
        if covers and abs(after - before) <= 0.05:
            result.update(status='ok', detail=f'{dims[0]}x{dims[1]}')
        else:
            result.update(status='failed',
                          detail=f'verification failed: covers={len(covers)} '
                                 f'duration {before}->{after}')
    except Exception as e:
        result.update(status='failed', detail=f'{type(e).__name__}: {e}')
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('root', nargs='?', default='~/Music',
                    help='directory to scan recursively (default: ~/Music)')
    ap.add_argument('--cache-dir', default='/tmp/opencode/youtube-thumbs')
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--force', action='store_true',
                    help='replace cover art that is already present')
    ap.add_argument('--no-archive', action='store_true',
                    help='do not look up archived thumbnails for deleted videos')
    ap.add_argument('--report', help='write a JSON report to this path')
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()
    cache = Path(args.cache_dir).expanduser()
    cache.mkdir(parents=True, exist_ok=True)

    items = []
    for pattern in AUDIO_EXTS:
        for path in sorted(root.rglob(pattern)):
            vid = video_id(path.name)
            if vid:
                items.append((path, vid))
    print(f'Found {len(items)} audio files with YouTube IDs under {root}', flush=True)

    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(embed, p, v, cache, args.force, not args.no_archive)
                   for p, v in items]
        for i, future in enumerate(as_completed(futures), 1):
            result = future.result()
            results.append(result)
            if i % 25 == 0 or result['status'] != 'ok':
                print(f"{i}/{len(items)} {result['status']}: "
                      f"{Path(result['file']).name} ({result['detail']})", flush=True)

    summary = {}
    for result in results:
        summary[result['status']] = summary.get(result['status'], 0) + 1
    print('Summary:', summary, flush=True)
    if args.report:
        Path(args.report).write_text(json.dumps(results, indent=2, ensure_ascii=False))
        print('Report:', args.report, flush=True)


if __name__ == '__main__':
    sys.exit(main())
