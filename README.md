# Media File Validator

A Python tool for checking video deliveries against technical specifications. It scans a folder, reads file metadata with FFmpeg's `ffprobe`, applies a configurable profile, and reports what passed or needs attention.

Use it as a command-line tool or through the local MediaCheck web dashboard. Profiles are stored in JSON, so delivery requirements can be changed without changing the validation code.

## What it does

- Scans a folder for supported video file extensions, optionally including subfolders.
- Reads the container, duration, resolution, frame rate, bitrate, video codec, and first audio stream's codec, channel count, and sample rate.
- Checks the metadata against a selected profile.
- Gives each file one of four outcomes: `PASS`, `PASS_WITH_WARNINGS`, `FAIL`, or `UNREADABLE`.
- Includes the failed rules and warnings in a CSV report.
- Continues after unreadable files and records errors in the log.
- Supports parallel processing for larger folders.
- Provides a local web dashboard with live progress, searchable results, file details, issue summaries, bitrate distribution, logs, and CSV download.

## Requirements

- Windows, macOS, or Linux
- Python 3.10 or newer
- FFmpeg installed, with `ffprobe` available on `PATH`

Check that `ffprobe` is available before running a scan:

```console
ffprobe -version
```

On Windows, if that command is not recognized, install a Windows FFmpeg build and reopen your terminal. The [FFmpeg download page](https://ffmpeg.org/download.html) links to Windows builds.

## Install

Open a terminal in the project folder and create a virtual environment:

```console
py -m venv .venv
```

Activate it using the command for your terminal.

**Command Prompt:**

```cmd
call .venv\Scripts\activate.bat
```

**PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

Then install the project:

```console
python -m pip install -e .
```

The editable install makes the `media_validator` package available to this environment while keeping source files in the project. To install the optional development dependency group as well, use `python -m pip install -e ".[dev]"`.

## Command-line usage

Run a folder scan with the default profile (`broadcast_hd`):

```console
python -m media_validator.cli "C:\Media\Incoming"
```

Choose a profile and report path:

```console
python -m media_validator.cli "C:\Media\Incoming" --profile ott_1080p --output reports\ott-results.csv
```

Include subfolders and probe four files at a time:

```console
python -m media_validator.cli "C:\Media\Incoming" --profile social_720p --recursive --workers 4
```

See all command options:

```console
python -m media_validator.cli --help
```

The CLI writes a CSV report and a log file. By default, these are `validation_report.csv` and `validator.log` in the current directory. The output folder is created when needed. The default spec file is `profiles/spec.json`.

### CLI options

- `folder` — folder to scan (required)
- `--profile` — profile name; defaults to `broadcast_hd`
- `--spec` — spec JSON path; defaults to `profiles/spec.json`
- `--output` — CSV destination; defaults to `validation_report.csv`
- `--recursive` — include files in subfolders
- `--workers` — number of concurrent probes; defaults to `1`
- `--timeout` — maximum seconds allowed for each `ffprobe` process; defaults to `30`
- `--ffprobe` — executable name or path; defaults to `ffprobe`
- `--log` — log file path; defaults to `validator.log`

## Web dashboard

Start the dashboard from the project folder after activating the virtual environment:

```console
python -m media_validator.web
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) in a browser. Keep the terminal window running while you use the dashboard. Stop the server with **Ctrl+C**.

### Run a dashboard scan

1. On the **Run** page, enter the full path to a folder on the computer running the dashboard. For example, `C:\Users\YourName\Videos\ToCheck`.
2. Choose a profile.
3. Turn on **Include subfolders** if needed.
4. Leave **Parallel processing** on to use the selected worker count, or turn it off to use one worker.
5. Select **Run Validation**. Progress updates as files finish.
6. Open **Results** to filter and inspect files, or download the CSV. **Insights** summarizes common issues, statuses, bitrates, and run logs.

The dashboard sends the folder path to the Python process on the same computer; it does not upload the videos to a cloud service. The path must be accessible to the account running the dashboard. The web server listens on `127.0.0.1` by default. To change its port:

```console
python -m media_validator.web --port 9000
```

Then open `http://127.0.0.1:9000`.

### Dashboard API

The browser and local Python server communicate over HTTP:

- `GET /api/profiles` returns profiles and severity settings.
- `POST /api/validate` starts a run and returns a job ID.
- `GET /api/jobs/<job-id>` returns progress, logs, and result rows.
- `GET /api/reports/<job-id>` downloads the CSV for a finished run.

The job state and CSV are held in memory. Restarting the server clears them, so download reports you need before stopping the server. The dashboard currently limits each run to 5,000 files and 16 workers.

## Included profiles

Profiles are defined in [`profiles/spec.json`](profiles/spec.json).

| Profile | Video minimums | Audio | Allowed extensions |
| --- | --- | --- | --- |
| `broadcast_hd` | 1920×1080, 25 fps, 8 Mbps | Required, 2+ channels, 48 kHz | `.mp4`, `.mov`, `.mxf`, `.mkv` |
| `ott_1080p` | 1920×1080, 23.976 fps, 4 Mbps | Required, 2+ channels, 44.1 or 48 kHz | `.mp4`, `.mov`, `.mkv`, `.webm` |
| `social_720p` | 1280×720, 24 fps, 1.5 Mbps | Optional, mono or more, 44.1 or 48 kHz | `.mp4`, `.mov`, `.mkv`, `.webm` |

These are example profiles. Adjust them to match the delivery requirements you actually need to enforce.

## Customize a profile

Each profile can define:

- `description` — a short label for the target.
- `video.min_width`, `video.min_height` — minimum dimensions in pixels.
- `video.min_fps` — minimum frame rate.
- `video.min_bitrate` — minimum bitrate in bits per second.
- `video.codecs` — accepted video codec names reported by ffprobe.
- `audio.required` — whether an audio stream must exist.
- `audio.codecs` — accepted audio codec names.
- `audio.min_channels` — minimum number of audio channels.
- `audio.sample_rates` — accepted sample rates in Hz.
- `container_extensions` — accepted filename extensions, including the leading dot.
- `duration.min_seconds` — minimum duration in seconds.

For example, to require at least 30 fps, edit the chosen profile in `profiles/spec.json`:

```json
"video": {
  "min_width": 1920,
  "min_height": 1080,
  "min_fps": 30,
  "min_bitrate": 8000000,
  "codecs": ["h264", "hevc"]
}
```

Severity overrides are in the top-level `validation` object. The included settings make variable frame rate and unexpected sample rates warnings, and missing required audio an error. Other rule violations are errors. Use `"error"` or `"warning"` for a supported override.

## Results and CSV fields

The CSV has one row per scanned video and includes:

- `file` — path to the file.
- `status` — `PASS`, `PASS_WITH_WARNINGS`, `FAIL`, or `UNREADABLE`.
- `container`, `duration_seconds`, `width`, `height`, `fps`, `bitrate`.
- `video_codec`, `frame_rate_mode`.
- `audio_codec`, `audio_channels`, `audio_sample_rate`.
- `errors`, `warnings`, `issues` — explanatory text for failed rules and warnings.

`errors` and `warnings` are separate; `issues` combines them for quick summaries. `UNREADABLE` results include a reason such as a missing `ffprobe`, zero-byte file, probe timeout, corrupt file, or missing video stream.

## How validation works

For each supported file, the validator runs `ffprobe` with format and stream output in JSON. It converts frame-rate fractions such as `30000/1001` to a numeric rate, extracts metadata, and compares those values with the selected profile. A file with any errors is `FAIL`; with warnings but no errors it is `PASS_WITH_WARNINGS`; with neither it is `PASS`. Probe and file errors become `UNREADABLE`, and do not stop the rest of the scan.

## Project layout

```text
Media_File_Validator/
├── profiles/
│   └── spec.json             # Delivery profiles and severity settings
├── src/media_validator/
│   ├── core.py               # ffprobe, metadata parsing, validation rules
│   ├── cli.py                # Command-line entry point
│   ├── web.py                # Local HTTP server and dashboard API
│   └── __init__.py
├── web/
│   ├── index.html            # Dashboard pages
│   ├── styles.css            # Dashboard layout and styles
│   └── app.js                # Browser UI and API requests
├── pyproject.toml            # Package metadata and commands
├── requirements.txt
└── README.md
```

## Technical notes and limitations

- Only the first video stream and first audio stream are checked. Additional tracks are ignored.
- Variable-frame-rate detection compares ffprobe's average and nominal rates. This is a heuristic, not a frame-by-frame analysis.
- The bitrate check uses the container bitrate when available, falling back to the video stream bitrate. Container bitrate can include audio, so it is an approximation of video-only bitrate.
- The dashboard keeps jobs and CSVs in memory; it is intended for local use, not as a production multi-user server.
- A missing `ffprobe` is an environment setup problem and results in `UNREADABLE` for each attempted file until FFmpeg is available on the server process's `PATH`.
