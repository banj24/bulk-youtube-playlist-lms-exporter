"""
Bulk YouTube Playlist LMS Exporter - v2
=======================================
Exports metadata from one or more YouTube playlists into a CSV suitable for
LMS/course catalog workflows.

Improvements over v1:
  - Switched from fragile HTML scraping to yt-dlp
  - Extracts title, channel, duration, views, upload date, thumbnails, and text
  - Retries transient network failures with exponential backoff
  - Streams CSV rows so completed work is preserved during long runs
  - Deduplicates videos across playlists
  - Accepts playlist URLs, bare playlist IDs, or a text file of inputs
"""

import csv
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

try:
    import yt_dlp
except ImportError:
    sys.exit("ERROR: yt-dlp is required. Install with: pip install yt-dlp")

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s: %(message)s",
)
log = logging.getLogger(__name__)

YT_PLAYLIST_BASE = "https://www.youtube.com/playlist?list="
YT_VIDEO_BASE = "https://www.youtube.com/watch?v="

CSV_HEADERS = [
    "playlist_id",
    "playlist_title",
    "playlist_url",
    "video_index",
    "video_id",
    "video_title",
    "channel_name",
    "video_url",
    "duration_seconds",
    "duration_formatted",
    "view_count",
    "upload_date",
    "thumbnail_url",
    "description_snippet",
]

MAX_RETRIES = 3
RETRY_DELAY = 2


def extract_playlist_id(raw: str) -> Optional[str]:
    """Return a playlist ID from a URL or bare ID string."""
    raw = raw.strip()
    match = re.search(r"[?&]list=([a-zA-Z0-9_-]+)", raw)
    if match:
        return match.group(1)
    if re.fullmatch(r"[a-zA-Z0-9_-]{2,}", raw):
        return raw
    return None


def build_playlist_url(playlist_id: str) -> str:
    return f"{YT_PLAYLIST_BASE}{playlist_id}"


def format_duration(seconds: Optional[int]) -> str:
    """Convert integer seconds to HH:MM:SS or MM:SS."""
    if not seconds:
        return ""
    h, remainder = divmod(int(seconds), 3600)
    m, s = divmod(remainder, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def format_upload_date(raw: Optional[str]) -> str:
    """Convert YYYYMMDD to YYYY-MM-DD."""
    if raw and len(raw) == 8:
        try:
            return datetime.strptime(raw, "%Y%m%d").strftime("%Y-%m-%d")
        except ValueError:
            pass
    return raw or ""


def thumbnail_url(video_id: str) -> str:
    if not video_id:
        return ""
    return f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"


def truncate(text: str, max_chars: int = 200) -> str:
    if not text:
        return ""
    text = text.replace("\n", " ").strip()
    return text[:max_chars] + "..." if len(text) > max_chars else text


def _ydl_opts(flat: bool = True) -> dict:
    """Return yt-dlp options. flat=True is fast and avoids per-video downloads."""
    return {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist" if flat else False,
        "skip_download": True,
        "ignoreerrors": True,
        "socket_timeout": 15,
    }


def fetch_playlist(playlist_url: str) -> Optional[dict]:
    """Fetch playlist metadata with retry logic."""
    delay = RETRY_DELAY
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with yt_dlp.YoutubeDL(_ydl_opts(flat=True)) as ydl:
                info = ydl.extract_info(playlist_url, download=False)
            if info:
                return info
            log.warning("Empty response for %s (attempt %d)", playlist_url, attempt)
        except yt_dlp.utils.DownloadError as exc:
            log.warning("Download error on attempt %d: %s", attempt, exc)
        except Exception as exc:
            log.warning("Unexpected error on attempt %d: %s", attempt, exc)

        if attempt < MAX_RETRIES:
            print(f"  WARNING: retry {attempt}/{MAX_RETRIES - 1} in {delay}s...")
            time.sleep(delay)
            delay *= 2

    return None


def export_bulk_playlists(
    urls: List[str],
    output_file: str = "lms_courses.csv",
) -> None:
    output_path = Path(output_file)
    seen_video_ids: set[str] = set()

    stats = {
        "playlists_ok": 0,
        "playlists_failed": 0,
        "videos_total": 0,
        "videos_skipped": 0,
        "videos_duplicate": 0,
    }

    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(CSV_HEADERS)

        for raw_url in urls:
            playlist_id = extract_playlist_id(raw_url)
            if not playlist_id:
                print(f"\nERROR: skipping invalid URL/ID: {raw_url!r}")
                stats["playlists_failed"] += 1
                continue

            playlist_url = build_playlist_url(playlist_id)
            print(f"\nFetching playlist: {playlist_id}")

            info = fetch_playlist(playlist_url)
            if not info:
                print(f"  ERROR: failed after {MAX_RETRIES} attempts; skipping.")
                stats["playlists_failed"] += 1
                continue

            playlist_title = info.get("title") or info.get("id") or "Unknown Playlist"
            entries = list(info.get("entries") or [])
            total_entries = len(entries)

            print(f'  OK: "{playlist_title}" ({total_entries} entries)')
            stats["playlists_ok"] += 1

            video_index = 0

            for entry in entries:
                if not entry:
                    stats["videos_skipped"] += 1
                    continue

                video_id = entry.get("id") or entry.get("videoId") or ""
                if not video_id:
                    stats["videos_skipped"] += 1
                    continue

                if video_id in seen_video_ids:
                    stats["videos_duplicate"] += 1
                    continue
                seen_video_ids.add(video_id)

                video_index += 1
                stats["videos_total"] += 1

                duration_sec = entry.get("duration")

                writer.writerow(
                    [
                        playlist_id,
                        playlist_title,
                        playlist_url,
                        video_index,
                        video_id,
                        entry.get("title") or "Unknown Title",
                        entry.get("channel") or entry.get("uploader") or "",
                        f"{YT_VIDEO_BASE}{video_id}",
                        duration_sec or "",
                        format_duration(duration_sec),
                        entry.get("view_count") or "",
                        format_upload_date(entry.get("upload_date")),
                        thumbnail_url(video_id),
                        truncate(entry.get("description") or ""),
                    ]
                )
                csv_file.flush()

            print(
                f"  Wrote {video_index} videos "
                f"({total_entries - video_index} skipped/duplicate)"
            )

    print("\n" + "=" * 50)
    print("DONE")
    print(f"   Output file     : {output_path.resolve()}")
    print(f"   Playlists OK    : {stats['playlists_ok']}")
    print(f"   Playlists failed: {stats['playlists_failed']}")
    print(f"   Videos exported : {stats['videos_total']}")
    print(f"   Skipped         : {stats['videos_skipped']} (unavailable/no ID)")
    print(f"   Duplicates      : {stats['videos_duplicate']} (cross-playlist dedup)")
    print("=" * 50)


def _parse_cli_input(raw: str) -> List[str]:
    """
    Accept comma-separated, newline-separated, or space-separated URLs.
    Also accepts a text file path with one URL or playlist ID per line.
    """
    raw = raw.strip()
    if Path(raw).is_file():
        urls = Path(raw).read_text(encoding="utf-8").splitlines()
    elif "," in raw:
        urls = raw.split(",")
    elif "\n" in raw:
        urls = raw.splitlines()
    else:
        urls = raw.split()
    return [u.strip() for u in urls if u.strip()]


if __name__ == "__main__":
    print("\nBULK YOUTUBE PLAYLIST LMS EXPORTER v2")
    print("=" * 39)
    print("\nPaste playlist URLs or IDs separated by commas, spaces, or newlines.")
    print("You can also enter a path to a .txt file with one item per line.\n")

    user_input = input(">> ").strip()
    if not user_input:
        sys.exit("No input provided. Exiting.")

    playlist_urls = _parse_cli_input(user_input)
    if not playlist_urls:
        sys.exit("No valid URLs found. Exiting.")

    print(f"\n{len(playlist_urls)} playlist(s) queued.")

    out = input("\nOutput filename [lms_courses.csv]: ").strip()
    output_file = out if out else "lms_courses.csv"
    if not output_file.endswith(".csv"):
        output_file += ".csv"

    export_bulk_playlists(playlist_urls, output_file)
