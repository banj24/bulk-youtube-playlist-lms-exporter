# Bulk YouTube Playlist LMS Exporter

A Python command-line utility for exporting metadata from one or more YouTube
playlists into a CSV file for LMS imports, course catalogs, content audits, and
training resource management.

The exporter uses `yt-dlp` for playlist extraction, writes results incrementally
to avoid losing progress during long runs, and deduplicates videos across all
submitted playlists.

## Features

- Export multiple YouTube playlists in a single run.
- Accept playlist URLs, bare playlist IDs, or a text file with one item per line.
- Generate LMS-friendly CSV rows with playlist and video metadata.
- Capture video title, channel, URL, duration, view count, upload date,
  thumbnail URL, and description snippet.
- Deduplicate repeated videos across playlists.
- Retry transient extraction failures with exponential backoff.
- Skip unavailable, private, or malformed playlist entries without stopping the
  whole export.
- Stream each row to disk immediately so partial results survive interruptions.
- Print per-playlist progress and a final export summary.

## CSV Columns

The generated CSV includes:

- `playlist_id`
- `playlist_title`
- `playlist_url`
- `video_index`
- `video_id`
- `video_title`
- `channel_name`
- `video_url`
- `duration_seconds`
- `duration_formatted`
- `view_count`
- `upload_date`
- `thumbnail_url`
- `description_snippet`

## Requirements

- Python 3.9 or newer
- `yt-dlp`

Install dependencies:

```bash
pip install -r requirements.txt
```

## Usage

Run the exporter:

```bash
python bulk_playlist_extractor.py
```

When prompted, paste playlist URLs or IDs separated by commas, spaces, or
newlines. You can also enter the path to a text file containing one playlist URL
or ID per line.

The default output file is `lms_courses.csv`. You can provide a custom CSV file
name when prompted.

## Example Input

```text
https://www.youtube.com/playlist?list=PLxxxx
PLyyyy
```

## Notes

This tool only exports metadata. It does not download videos.
