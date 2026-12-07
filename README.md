# Catpops Media Studio Pro

This development build provides a Windows desktop downloader and offline media workspace. The app stores preferences and operation summaries in a local SQLite database. It has no account or paid API requirement.

## Run

1. Install Python 3.14 for the tested development environment, FFmpeg with FFprobe, and Deno. Other Python versions require separate dependency validation.
2. Run `setup.bat` and open a fresh terminal if dependency installers changed PATH.
3. Run `run.bat`.

The portable build and the installer include the Python runtime. FFmpeg, FFprobe and Deno are external prerequisites, and optional Demucs uses a separate Python environment when running from an EXE.

## Use

- **Dashboard** provides shortcuts to the audio-replacement workflow and batch downloads. **Try with sample files** loads a four-second demo video and a separate demo music track so you can save a test export right away.
- **Downloads & batch** accepts pasted media URLs as removable badges. Choose a maximum resolution for video or an audio file format, then download the batch. Resolution is a cap and actual results depend on the source. Download only media you are authorized to obtain.
- **Local media** accepts files, folders and drag-and-drop. Extract audio, export MP4 or silent video, or request optional Demucs vocals.
- **Video Studio** adds compression, portrait and landscape fit, rotation, horizontal flip, first-frame extraction and GIF export. Set start and duration to trim the input.
- **Add audio to video** lets you choose videos, choose an audio track, and save a new MP4. **Replace original sound** mutes the source, while **Keep original sound and mix both** preserves it. A shorter replacement track is padded with silence. Open this workspace from Video Studio to reuse its current queue.
- **Audio Studio** adds WAV, MP3, FLAC and Opus presets, loudness normalization, fade-in and mono conversion. Set start and duration to trim the input.
- **Image Studio** adds PNG, JPEG and WebP conversion, resizing and metadata removal via decoded PNG export.
- **History** shows recent operation results. **Settings** saves light or dark appearance. Press **Ctrl+K** to open a workspace.

## Build and verify

- `build.bat` creates `dist\CatpopsMediaStudio\CatpopsMediaStudio.exe`. Keep the entire output folder together.
- `build_installer.bat` creates `dist\CatpopsMediaStudio_Setup.exe` using Inno Setup 6.
- `python -m unittest discover -s tests` runs local integration checks with FFmpeg and FFprobe on PATH.
- `requirements-lock.txt` records the exact installed Windows development dependencies used for this build.

This is a development build. Live platform downloads, local AI model workflows, editing-assistant integration, signed updates and commercial redistribution remain pending validation or implementation. Review THIRD_PARTY_NOTICES.txt before packaging a public distribution.
