# SPDX-License-Identifier: GPL-3.0-or-later

"""FFmpeg export tool specifications shared by the desktop workspaces."""
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class Tool:
    label: str
    extension: str
    options: tuple[str, ...]
    input_options: tuple[str, ...] = ()


@dataclass(frozen=True)
class AudioOverlay:
    audio: Path
    mute_original: bool

    @property
    def label(self):
        return 'Replace video audio' if self.mute_original else 'Add audio to video'


AUDIO = (
    Tool("WAV · 48 kHz / 24-bit stereo", "wav", ("-vn", "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2")),
    Tool("MP3 · 320 kbps", "mp3", ("-vn", "-c:a", "libmp3lame", "-b:a", "320k")),
    Tool("Normalize speech loudness", "wav", ("-vn", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "pcm_s24le", "-ar", "48000")),
    Tool("Fade in · 1 second", "wav", ("-vn", "-af", "afade=t=in:d=1", "-c:a", "pcm_s24le")),
    Tool("Convert to mono", "wav", ("-vn", "-ac", "1", "-c:a", "pcm_s24le")),
    Tool("Convert to FLAC", "flac", ("-vn", "-c:a", "flac")),
    Tool("Convert to Opus", "opus", ("-vn", "-c:a", "libopus", "-b:a", "128k")),
)
VIDEO_CODEC = ("-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart")
VIDEO = (
    Tool("Compress to MP4", "mp4", (*VIDEO_CODEC, "-crf", "27")),
    Tool("1080p landscape · fit", "mp4", ("-vf", "scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1", *VIDEO_CODEC)),
    Tool("1080p vertical · fit", "mp4", ("-vf", "scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1", *VIDEO_CODEC)),
    Tool("Rotate 90° clockwise", "mp4", ("-vf", "transpose=clock,pad=ceil(iw/2)*2:ceil(ih/2)*2", *VIDEO_CODEC)),
    Tool("Flip horizontally", "mp4", ("-vf", "hflip,pad=ceil(iw/2)*2:ceil(ih/2)*2", *VIDEO_CODEC)),
    Tool("Extract the first frame", "png", ("-frames:v", "1")),
    Tool("Convert to GIF · first 10 seconds", "gif", ("-t", "10", "-vf", "fps=12,scale=480:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse", "-an")),
)
IMAGE = (
    Tool("Convert to PNG", "png", ("-frames:v", "1")),
    Tool("Convert to JPEG", "jpg", ("-frames:v", "1", "-q:v", "3")),
    Tool("Compress to WebP", "webp", ("-frames:v", "1", "-quality", "82")),
    Tool("Resize to 1080 px wide", "png", ("-frames:v", "1", "-vf", "scale=1080:-1:flags=lanczos")),
    Tool("Strip image metadata", "png", ("-frames:v", "1", "-map_metadata", "-1")),
)


def export_tool(ffmpeg, tool, source, out, run, unique):
    """Stage output locally so interrupted encodes do not expose partial media."""
    with TemporaryDirectory(dir=out) as directory:
        staged = Path(directory) / f"export.{tool.extension}"
        run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
             *tool.input_options, "-i", str(source), *tool.options, str(staged)])
        destination = unique(out / f"{source.stem}_{tool.label.split(' · ')[0].lower().replace(' ', '_')}.{tool.extension}")
        staged.rename(destination)
        return destination


def overlay_audio(ffmpeg, request, source, out, run, unique):
    audio_filter = '[1:a:0]apad[track]'
    if not request.mute_original and has_audio(ffmpeg, source):
        audio_filter = "[0:a:0][1:a:0]amix=duration=longest:weights='0.5 0.5':normalize=0,apad[track]"

    base = [ffmpeg, '-nostdin', '-hide_banner', '-loglevel', 'error', '-n',
            '-i', str(source), '-i', str(request.audio), '-filter_complex', audio_filter,
            '-map', '0:V:0', '-map', '[track]', '-c:a', 'aac', '-b:a', '192k',
            '-shortest', '-movflags', '+faststart']
    with TemporaryDirectory(dir=out) as directory:
        staged = Path(directory) / 'video.mp4'
        try:
            run([*base, '-c:v', 'copy', str(staged)])
        except RuntimeError:
            staged.unlink(missing_ok=True)
            run([*base, '-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p',
                 '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', str(staged)])
        destination = unique(out / f'{source.stem}_with_audio.mp4')
        staged.rename(destination)
        return destination


def has_audio(ffmpeg, source):
    sibling = Path(ffmpeg).with_name('ffprobe.exe')
    ffprobe = str(sibling) if sibling.is_file() else shutil.which('ffprobe')
    if not ffprobe:
        raise RuntimeError('FFprobe is required to mix with the original audio.')
    result = subprocess.run(
        [ffprobe, '-v', 'error', '-select_streams', 'a:0', '-show_entries',
         'stream=index', '-of', 'csv=p=0', str(source)],
        capture_output=True, text=True, errors='replace',
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'Could not inspect the original audio.')
    return bool(result.stdout.strip())
