"""Probe video files and evaluate their metadata against a profile."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mxf", ".mkv", ".avi", ".webm", ".mpg", ".mpeg", ".ts", ".m4v"}


def parse_rate(value: str | None) -> float | None:
    """Parse ffprobe rates such as 30000/1001; reject N/A and zero denominators."""
    if not value or value in {"N/A", "0/0"}:
        return None
    try:
        result = float(Fraction(value))
        return result if result > 0 else None
    except (ValueError, ZeroDivisionError):
        return None


def load_profile(spec_path: Path, profile_name: str) -> dict[str, Any]:
    data = json.loads(spec_path.read_text(encoding="utf-8"))
    try:
        return data["profiles"][profile_name]
    except KeyError as exc:
        names = ", ".join(sorted(data.get("profiles", {})))
        raise ValueError(f"Unknown profile '{profile_name}'. Available profiles: {names}") from exc


def probe_file(path: Path, timeout: int = 30, ffprobe: str = "ffprobe") -> dict[str, Any]:
    if path.stat().st_size == 0:
        raise ValueError("zero-byte file")
    executable = shutil.which(ffprobe)
    if not executable:
        raise FileNotFoundError(f"'{ffprobe}' was not found. Install FFmpeg and ensure ffprobe is on PATH.")
    command = [executable, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"ffprobe exceeded {timeout}s timeout") from exc
    if result.returncode != 0:
        raise ValueError(result.stderr.strip() or f"ffprobe exited with code {result.returncode}")
    try:
        raw = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("ffprobe returned invalid JSON") from exc
    streams = raw.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise ValueError("no video stream found")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = raw.get("format", {})
    try:
        duration = float(fmt.get("duration") or video.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    try:
        bitrate = int(fmt.get("bit_rate") or video.get("bit_rate") or 0)
    except (TypeError, ValueError):
        bitrate = 0
    avg_fps = parse_rate(video.get("avg_frame_rate"))
    real_fps = parse_rate(video.get("r_frame_rate"))
    return {
        "file": str(path), "container": fmt.get("format_name", "unknown"), "duration_seconds": duration,
        "width": int(video.get("width") or 0), "height": int(video.get("height") or 0),
        "fps": avg_fps or real_fps, "bitrate": bitrate, "video_codec": video.get("codec_name", "unknown"),
        "frame_rate_mode": "variable" if avg_fps and real_fps and abs(avg_fps - real_fps) > 0.02 else "constant",
        "audio_codec": audio.get("codec_name") if audio else None,
        "audio_channels": int(audio.get("channels") or 0) if audio else 0,
        "audio_sample_rate": int(audio.get("sample_rate") or 0) if audio else 0,
        "file_extension": path.suffix.lower(),
    }


def validate(metadata: dict[str, Any], profile: dict[str, Any], validation: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a result row with status and all rule violations."""
    validation = validation or {}
    errors: list[str] = []
    warnings: list[str] = []
    video, audio = profile.get("video", {}), profile.get("audio", {})
    def report(rule: str, message: str, default: str = "error") -> None:
        (warnings if validation.get(rule, default) == "warning" else errors).append(message)

    if metadata["width"] < video.get("min_width", 0): errors.append(f"width {metadata['width']} < {video['min_width']}")
    if metadata["height"] < video.get("min_height", 0): errors.append(f"height {metadata['height']} < {video['min_height']}")
    fps = metadata.get("fps")
    if fps is None: errors.append("frame rate unavailable")
    elif fps < video.get("min_fps", 0): errors.append(f"fps {fps:.3f} < {video['min_fps']}")
    if metadata.get("bitrate", 0) < video.get("min_bitrate", 0): errors.append(f"bitrate {metadata.get('bitrate', 0)} < {video['min_bitrate']}")
    if video.get("codecs") and metadata.get("video_codec") not in video["codecs"]: errors.append(f"video codec {metadata.get('video_codec')} not in {', '.join(video['codecs'])}")
    if profile.get("container_extensions") and metadata.get("file_extension") not in profile["container_extensions"]: errors.append(f"container extension {metadata.get('file_extension')} not allowed")
    if metadata.get("duration_seconds", 0) < profile.get("duration", {}).get("min_seconds", 0): errors.append("duration below minimum")
    if audio.get("required") and not metadata.get("audio_codec"): report("no_audio", "audio stream missing")
    if metadata.get("audio_codec"):
        if audio.get("codecs") and metadata["audio_codec"] not in audio["codecs"]: errors.append(f"audio codec {metadata['audio_codec']} not in {', '.join(audio['codecs'])}")
        if metadata.get("audio_channels", 0) < audio.get("min_channels", 0): errors.append(f"audio channels {metadata.get('audio_channels', 0)} < {audio['min_channels']}")
        rates = audio.get("sample_rates", [])
        if rates and metadata.get("audio_sample_rate") not in rates: report("unexpected_sample_rate", f"sample rate {metadata.get('audio_sample_rate')} not in {rates}", "warning")
    if metadata.get("frame_rate_mode") == "variable": report("variable_frame_rate", "variable frame rate detected", "warning")
    status = "FAIL" if errors else "PASS_WITH_WARNINGS" if warnings else "PASS"
    return {**metadata, "status": status, "errors": "; ".join(errors), "warnings": "; ".join(warnings), "issues": "; ".join(errors + warnings)}


def validate_path(path: Path, profile: dict[str, Any], validation: dict[str, Any] | None = None, timeout: int = 30, ffprobe: str = "ffprobe") -> dict[str, Any]:
    try:
        return validate(probe_file(path, timeout=timeout, ffprobe=ffprobe), profile, validation)
    except (OSError, ValueError, TimeoutError) as exc:
        logger.error("Unable to read %s: %s", path, exc)
        return {"file": str(path), "status": "UNREADABLE", "errors": str(exc), "warnings": "", "issues": str(exc)}
