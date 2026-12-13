"""FFmpeg/FFprobe service — the single gateway to external media tools.

Per docs/architecture.md, every FFmpeg invocation goes through this module,
always with argument arrays (never shell strings). Generated files stay inside
the project workspace; user originals are never modified.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings
from app.utils.files import unique_filename

_PROBE_TIMEOUT = 60
_FFMPEG_TIMEOUT = 300
_WAV_HEADER_SIZE = 44
# ffmpeg reports digital silence as -inf; floor it so detectors can see it.
_SILENCE_FLOOR_DB = -120.0


class FFmpegError(RuntimeError):
    """Raised when an external media command fails."""


@dataclass(frozen=True)
class MediaInfo:
    """Normalized media metadata produced by ffprobe."""

    duration_seconds: float
    width: int | None
    height: int | None
    fps: float | None
    video_codec: str | None
    audio_codec: str | None
    sample_rate: int | None
    channels: int | None
    file_size_bytes: int
    format_name: str


@dataclass(frozen=True)
class SceneBoundary:
    """A detected scene change: timestamp plus detection strength."""

    time_seconds: float
    score: float


@dataclass(frozen=True)
class AudioLevel:
    """One sampled audio level: RMS in dBFS at a point in time."""

    time_seconds: float
    rms_db: float


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, check=False, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        binary = command[0]
        raise FFmpegError(
            f"'{binary}' not found. Install FFmpeg or set the LONGVID_FFMPEG_PATH/"
            "LONGVID_FFPROBE_PATH environment variables."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError(f"'{command[0]}' timed out after {timeout}s") from exc


def _parse_fps(raw: str | None) -> float | None:
    """Parse ffprobe's fraction fps strings like '30000/1001'."""
    if not raw or raw in {"0/0", "N/A"}:
        return None
    try:
        if "/" in raw:
            numerator, denominator = raw.split("/", maxsplit=1)
            if float(denominator) == 0:
                return None
            return round(float(numerator) / float(denominator), 3)
        return float(raw)
    except (TypeError, ValueError):
        return None


def probe_file(path: Path) -> MediaInfo:
    """Extract normalized media metadata. Raises FFmpegError on failure."""
    settings = get_settings()
    if not path.is_file():
        raise FFmpegError(f"Media file does not exist: {path}")

    result = _run(
        [
            settings.ffprobe_path,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        timeout=_PROBE_TIMEOUT,
    )
    if result.returncode != 0:
        raise FFmpegError(f"ffprobe failed: {result.stderr.strip() or result.stdout.strip()}")

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise FFmpegError("ffprobe returned unreadable output") from exc

    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})

    if video is None:
        raise FFmpegError(f"No video stream found in {path.name}")
    if "duration" not in fmt:
        raise FFmpegError(f"Could not determine duration of {path.name}")

    return MediaInfo(
        duration_seconds=float(fmt["duration"]),
        width=video.get("width"),
        height=video.get("height"),
        fps=_parse_fps(video.get("r_frame_rate")),
        video_codec=video.get("codec_name"),
        audio_codec=audio.get("codec_name") if audio else None,
        sample_rate=int(audio["sample_rate"]) if audio and audio.get("sample_rate") else None,
        channels=audio.get("channels") if audio else None,
        file_size_bytes=int(fmt.get("size", 0)),
        format_name=fmt.get("format_name", ""),
    )


def generate_thumbnail(video_path: Path, output_path: Path, at_seconds: float, width: int) -> Path:
    """Capture a single frame as JPEG into the workspace thumbnails dir."""
    settings = get_settings()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            settings.ffmpeg_path,
            "-y",
            "-ss",
            f"{max(at_seconds, 0):.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            f"scale={width}:-2",
            str(output_path),
        ],
        timeout=_FFMPEG_TIMEOUT,
    )
    if result.returncode != 0 or not output_path.is_file():
        raise FFmpegError(f"Thumbnail generation failed: {result.stderr.strip()}")
    return output_path


def generate_preview(
    video_path: Path, output_path: Path, duration_seconds: float, width: int
) -> Path:
    """Render a short, low-bitrate preview clip from the start of the video."""
    settings = get_settings()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    length = min(settings.preview_seconds, max(duration_seconds, 0.1))
    result = _run(
        [
            settings.ffmpeg_path,
            "-y",
            "-i",
            str(video_path),
            "-t",
            f"{length:.3f}",
            "-vf",
            f"scale={width}:-2",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-movflags",
            "+faststart",
            str(output_path),
        ],
        timeout=_FFMPEG_TIMEOUT,
    )
    if result.returncode != 0 or not output_path.is_file():
        raise FFmpegError(f"Preview generation failed: {result.stderr.strip()}")
    return output_path


def extract_audio(video_path: Path, output_path: Path, sample_rate: int, channels: int) -> Path:
    """Extract audio as mono WAV for transcription (implementation-guide §11).

    Output is PCM s16le at the target sample rate; the source video is only
    read. Used by the EXTRACT_AUDIO pipeline stage.
    """
    settings = get_settings()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = sample_rate or settings.audio_sample_rate
    channels = channels or settings.audio_channels
    result = _run(
        [
            settings.ffmpeg_path,
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            str(channels),
            "-ar",
            str(sample_rate),
            "-c:a",
            "pcm_s16le",
            str(output_path),
        ],
        timeout=_FFMPEG_TIMEOUT,
    )
    if result.returncode != 0:
        raise FFmpegError(f"Audio extraction failed: {result.stderr.strip()}")
    if not _is_valid_wav(output_path):
        raise FFmpegError("Audio extraction produced an empty or invalid WAV")
    return output_path


_HW_ENCODERS = ("h264_nvenc", "h264_qsv", "h264_amf")


def _probe_encoders() -> set[str]:
    """Encoder names compiled into the configured ffmpeg (empty on failure)."""
    settings = get_settings()
    try:
        result = subprocess.run(
            [settings.ffmpeg_path, "-hide_banner", "-encoders"],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return set(re.findall(r"\b[A-Za-z0-9_]+\b", result.stdout))


def _resolve_h264_encoder(configured: str, available: set[str]) -> str:
    """Pick the H.264 encoder for clip cuts (local GPU utilization).

    ``auto`` prefers hardware encoders the local ffmpeg was built with
    (nvenc/qsv/amf) and falls back to libx264; an explicit encoder name is
    trusted as configured (the cut path retries with libx264 on failure).
    """
    name = (configured or "auto").lower()
    if name == "auto":
        return next((encoder for encoder in _HW_ENCODERS if encoder in available), "libx264")
    return name


_probe_cache: dict[str, str] = {}


def _h264_encoder() -> str:
    """Configured/resolved encoder, probed at most once per configuration."""
    configured = get_settings().ffmpeg_encoder
    if configured not in _probe_cache:
        available = _probe_encoders() if configured.lower() == "auto" else set()
        _probe_cache[configured] = _resolve_h264_encoder(configured, available)
    return _probe_cache[configured]


def cut_clip(
    video_path: Path,
    output_path: Path,
    start_seconds: float,
    end_seconds: float,
    *,
    video_filters: Sequence[str] = (),
    audio_filter: str | None = None,
) -> Path:
    """Cut a time range out of a video into a new MP4.

    With no filters the range is stream-copied (lossless, fast). Any video
    filter (reframing, burned captions) forces a video re-encode; an audio
    filter re-encodes audio (e.g. loudness normalization). The caller supplies
    ready-made filter strings (see :func:`subtitles_filter`).
    """
    settings = get_settings()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    duration = max(end_seconds - start_seconds, 0.1)
    command = [
        settings.ffmpeg_path,
        "-y",
        "-ss",
        f"{max(start_seconds, 0):.3f}",
        "-i",
        str(video_path),
        "-t",
        f"{duration:.3f}",
    ]
    filters = list(video_filters)
    if not filters and audio_filter is None:
        command += ["-c", "copy"]
        command.append(str(output_path))
        result = _run(command, timeout=_FFMPEG_TIMEOUT)
        if result.returncode != 0 or not output_path.is_file():
            raise FFmpegError(f"Clip cut failed: {result.stderr.strip()}")
        return output_path

    def build(encoder: str | None) -> list[str]:
        attempt = list(command)
        if filters:
            attempt += [
                "-vf",
                ",".join(filters),
                "-c:v",
                encoder or "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
            ]
        else:
            attempt += ["-c:v", "copy"]
        if audio_filter is None:
            attempt += ["-c:a", "copy"]
        else:
            attempt += ["-af", audio_filter, "-c:a", "aac", "-b:a", "192k"]
        attempt.append(str(output_path))
        return attempt

    # Hardware encode when configured/probed; always fall back to libx264 so
    # a missing/broken GPU encoder can never sink a render (local GPU sprint).
    encoders = [_h264_encoder()] if filters else [None]
    if encoders[0] not in (None, "libx264"):
        encoders.append("libx264")
    result = None
    for encoder in encoders:
        result = _run(build(encoder), timeout=_FFMPEG_TIMEOUT)
        if result.returncode == 0 and output_path.is_file():
            return output_path
    raise FFmpegError(f"Clip cut failed: {result.stderr.strip() if result else 'unknown error'}")


_VIDEO_ENCODERS = {"h264": "libx264", "h265": "libx265"}


def export_clip(
    video_path: Path,
    output_path: Path,
    *,
    video_codec: str,
    audio_codec: str,
    crf: int,
    encoder_preset: str,
    audio_bitrate: str,
    max_width: int | None = None,
    container: str = "mp4",
) -> Path:
    """Transcode a clip into a delivery file for a platform preset (§24).

    The input is a finished clip (already cut, framed, captioned and
    normalized); this stage only re-encodes it to the target codecs, quality
    and resolution cap. Downgrades the width only when the source is larger.
    """
    settings = get_settings()
    try:
        video_encoder = _VIDEO_ENCODERS[video_codec]
    except KeyError as exc:
        raise FFmpegError(f"Unsupported export video codec: {video_codec!r}") from exc
    if audio_codec != "aac":
        raise FFmpegError(f"Unsupported export audio codec: {audio_codec!r}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        settings.ffmpeg_path,
        "-y",
        "-i",
        str(video_path),
        "-c:v",
        video_encoder,
        "-preset",
        encoder_preset,
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
    ]
    if video_encoder == "libx265":
        # hvc1 tag keeps HEVC playable in QuickTime/Safari.
        command += ["-tag:v", "hvc1"]
    if max_width is not None:
        info = probe_file(video_path)
        if info.width is not None and info.width > max_width:
            command += ["-vf", f"scale={max_width}:-2"]
    command += [
        "-c:a",
        audio_codec,
        "-b:a",
        audio_bitrate,
        "-movflags",
        "+faststart",
        "-f",
        container,
        str(output_path),
    ]
    result = _run(command, timeout=_FFMPEG_TIMEOUT)
    if result.returncode != 0 or not output_path.is_file():
        raise FFmpegError(f"Clip export failed: {result.stderr.strip()}")
    return output_path


def subtitles_filter(subtitles_path: Path) -> str:
    """Build a ``subtitles`` filter argument with FFmpeg-escaped path.

    On Windows the drive colon must be escaped inside the filtergraph.
    """
    escaped = subtitles_path.as_posix().replace("\\", "\\\\").replace(":", "\\:")
    return f"subtitles=filename='{escaped}'"


def _is_valid_wav(path: Path) -> bool:
    """Cheap structural check: RIFF/WAVE header plus a plausible data size."""
    if not path.is_file() or path.stat().st_size <= _WAV_HEADER_SIZE:
        return False
    with path.open("rb") as handle:
        header = handle.read(12)
    return header[:4] == b"RIFF" and header[8:12] == b"WAVE"


def detect_scenes(video_path: Path, threshold: float) -> list[SceneBoundary]:
    """Detect scene changes via FFmpeg's scene score filter.

    Uses libavfilter's frame-difference scene score (no external detector
    dependency); every FFmpeg call still flows through this service.
    """
    settings = get_settings()
    if not video_path.is_file():
        raise FFmpegError(f"Media file does not exist: {video_path}")
    result = _run(
        [
            settings.ffmpeg_path,
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{threshold})',showinfo",
            "-f",
            "null",
            "-",
        ],
        timeout=_FFMPEG_TIMEOUT,
    )
    # showinfo writes selected frames to stderr; parse pts_time + scene score.
    boundaries: list[SceneBoundary] = []
    for line in result.stderr.splitlines():
        if "Parsed_showinfo" not in line:
            continue
        time_match = re.search(r"pts_time:([0-9.]+)", line)
        score_match = re.search(r"scene_score=([0-9.]+)", line)
        if time_match is None:
            continue
        boundaries.append(
            SceneBoundary(
                time_seconds=float(time_match.group(1)),
                score=float(score_match.group(1)) if score_match else float(threshold),
            )
        )
    return boundaries


def audio_levels(audio_path: Path) -> list[AudioLevel]:
    """Sample the audio track's RMS level per frame using astats.

    Returns an empty list when the file has no decodable audio.
    """
    settings = get_settings()
    if not audio_path.is_file():
        raise FFmpegError(f"Media file does not exist: {audio_path}")
    result = _run(
        [
            settings.ffmpeg_path,
            "-i",
            str(audio_path),
            "-af",
            "astats=metadata=1:reset=1,ametadata=mode=print:file=-:key=lavfi.astats.Overall.RMS_level",
            "-f",
            "null",
            "-",
        ],
        timeout=_FFMPEG_TIMEOUT,
    )
    output = result.stdout + result.stderr
    levels: list[AudioLevel] = []
    current_time: float | None = None
    for line in output.splitlines():
        time_match = re.search(r"pts_time:([0-9.]+)", line)
        if time_match:
            current_time = float(time_match.group(1))
            continue
        if "RMS_level=" in line:
            value = line.split("RMS_level=", maxsplit=1)[1].strip()
            if current_time is None:
                continue
            if value in {"nan", "inf", "-nan"}:
                continue
            if value == "-inf":
                # Digital silence: floor it so silence detection still sees it.
                levels.append(AudioLevel(time_seconds=current_time, rms_db=_SILENCE_FLOOR_DB))
                continue
            try:
                rms_db = float(value)
            except ValueError:
                continue
            levels.append(AudioLevel(time_seconds=current_time, rms_db=rms_db))
    levels.sort(key=lambda level: level.time_seconds)
    return levels


def ensure_tool_available(binary: str) -> bool:
    """Check PATH for an external binary without running it."""
    return shutil.which(binary) is not None


def store_import_copy(source_path: Path, destination_dir: Path) -> Path:
    """Copy a user-selected video into a project workspace source/ dir.

    The original file is only read; the copy keeps the workspace
    self-contained and non-destructive.
    """
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / unique_filename(source_path.name)
    shutil.copy2(source_path, destination)
    return destination
