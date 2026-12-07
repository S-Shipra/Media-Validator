# Media File Validator

A Python CLI that probes video files with FFmpeg's `ffprobe`, checks them against configurable delivery profiles, and writes a CSV report with `PASS`, `PASS_WITH_WARNINGS`, `FAIL`, or `UNREADABLE` results.

## Requirements

- Python 3.10 or newer
- FFmpeg installed, with `ffprobe` available on your PATH

## Install

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Run

From the project root:

```powershell
media-validator "C:\Media\Incoming" --profile broadcast_hd --output reports\broadcast.csv
```

Available profiles: `broadcast_hd`, `ott_1080p`, `social_720p`.

```powershell
media-validator .\samples --profile ott_1080p --recursive --workers 4 --timeout 45
```

Use `python -m media_validator.cli --help` for all options. The default spec is `profiles/spec.json`; a custom JSON spec can be supplied with `--spec`. A run writes `validation_report.csv` and `validator.log` by default. Video extensions are filtered before probing; folders with no matching files still produce a header-only report.

## Web dashboard

Start the local dashboard from the project root:

```powershell
media-validator-web
```

Then open [http://127.0.0.1:8765](http://127.0.0.1:8765). The dashboard has Run, Results, and Insights pages and exports the latest results as CSV. Enter a folder path that is visible to the computer running the dashboard. Use `media-validator-web --port 9000` to select another port.

## Configure profiles

Edit `profiles/spec.json`. Video rules support minimum width, height, fps, bitrate and allowed codecs. Audio rules support whether audio is required, accepted codecs, channel minimum and accepted sample rates. Unsupported sample rates and variable frame rate are warnings by default; missing audio is an error when the profile requires it. Threshold rules are errors.

Frame rates are parsed as rational numbers, so values such as `30000/1001` are evaluated as about 29.97 fps. VFR detection compares ffprobe's average and nominal rates and is a useful heuristic, not a frame-by-frame proof.

## Report fields

The CSV includes file path, status, container, duration, dimensions, fps, bitrate, codecs, audio properties, and separate error/warning details. `UNREADABLE` covers zero-byte files, damaged or unsupported media, missing ffprobe, and timeouts; the run continues with later files.
