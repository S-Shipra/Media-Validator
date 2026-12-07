"""Command line interface for media-validator."""
from __future__ import annotations

import argparse
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from .core import VIDEO_EXTENSIONS, load_profile, validate_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate video files against a delivery specification.")
    parser.add_argument("folder", type=Path, help="Folder to scan")
    parser.add_argument("--profile", default="broadcast_hd", help="Profile name (default: broadcast_hd)")
    parser.add_argument("--spec", type=Path, default=Path("profiles/spec.json"), help="Path to spec.json")
    parser.add_argument("--output", type=Path, default=Path("validation_report.csv"), help="CSV report path")
    parser.add_argument("--recursive", action="store_true", help="Include subfolders")
    parser.add_argument("--workers", type=int, default=1, help="Parallel ffprobe workers (default: 1)")
    parser.add_argument("--timeout", type=int, default=30, help="Seconds allowed per file")
    parser.add_argument("--ffprobe", default="ffprobe", help="ffprobe executable name or path")
    parser.add_argument("--log", type=Path, default=Path("validator.log"), help="Log file path")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    logging.basicConfig(filename=args.log, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not args.folder.is_dir():
        raise SystemExit(f"Input folder does not exist: {args.folder}")
    if args.workers < 1 or args.timeout < 1:
        raise SystemExit("--workers and --timeout must be positive integers")
    try:
        import json
        spec_data = json.loads(args.spec.read_text(encoding="utf-8"))
        profile = load_profile(args.spec, args.profile)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Could not load spec: {exc}") from exc
    iterator = args.folder.rglob("*") if args.recursive else args.folder.glob("*")
    paths = sorted(p for p in iterator if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS)
    if args.workers == 1:
        rows = [validate_path(p, profile, spec_data.get("validation"), args.timeout, args.ffprobe) for p in paths]
    else:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            rows = list(pool.map(lambda p: validate_path(p, profile, spec_data.get("validation"), args.timeout, args.ffprobe), paths))
    columns = ["file", "status", "container", "duration_seconds", "width", "height", "fps", "bitrate", "video_codec", "frame_rate_mode", "audio_codec", "audio_channels", "audio_sample_rate", "errors", "warnings", "issues"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=columns).to_csv(args.output, index=False)
    counts = Counter(row["status"] for row in rows)
    issue_counts = Counter(issue.strip() for row in rows for issue in row.get("issues", "").split(";") if issue.strip())
    print(f"Profile: {args.profile}\nFiles scanned: {len(rows)}")
    for status in ("PASS", "PASS_WITH_WARNINGS", "FAIL", "UNREADABLE"):
        print(f"{status}: {counts[status]}")
    print(f"Report: {args.output}")
    if issue_counts:
        print(f"Most common issue: {issue_counts.most_common(1)[0][0]} ({issue_counts.most_common(1)[0][1]} files)")
    else:
        print("Most common issue: none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
