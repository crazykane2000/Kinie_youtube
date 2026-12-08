# Catpops Media Studio Pro

**A Windows desktop app for adding audio to video, extracting audio in bulk, and converting media offline.** Use it to replace the sound in an MP4, add a voiceover or background music, or export audio from several videos in one go. Local editing runs on your PC without an account or paid API.

[Windows installation guide](docs/INSTALLATION.md) · [Try the included samples](#try-the-sample-video-and-music) · [Screenshots](#screenshots)

## Windows quick start

1. On GitHub, select **Code → Download ZIP** and extract the ZIP to a folder.
2. Install **64-bit Python 3.14**, then run `setup.bat` in the extracted folder.
3. Open a fresh terminal if setup installed FFmpeg or Deno. Double-click `run.bat` to launch.

The [installation guide](docs/INSTALLATION.md) covers official downloads, dependency checks, common fixes, and how to build the Windows EXE or installer. GitHub's **Download ZIP** contains the source code.

## One-file Windows installer

The project can build `CatpopsMediaStudio_Standalone_Setup.exe` with Python, FFmpeg, FFprobe, and Deno included. Setup shows the [installation agreement](installer/INSTALLATION_AGREEMENT.txt) before installing. The [distribution guide](docs/DISTRIBUTION.md) covers building, testing, and reviewing the bundled dependencies.

## What you can do

| Task | Workspace |
| --- | --- |
| Add music or a voiceover to a video, mute the original audio, or mix both tracks | **Add audio to video** |
| Extract audio from multiple videos as WAV, MP3, FLAC, or AAC | **Downloads & batch → Local media** |
| Save an MP3 and a plain-text speech transcript | **Downloads & batch → MP3 + transcript** under links or local media |
| Export an MP4 with audio, make a silent video, or save separate audio and video files | **Downloads & batch → Local media** |
| Trim, compress, resize, rotate, export a GIF, or capture the first frame | **Video Studio** |
| Trim, normalize loudness, fade in, convert to mono, or export audio | **Audio Studio** |
| Convert images to PNG, JPEG, or WebP and resize or strip metadata | **Image Studio** |
| Paste multiple media URLs and download video or audio where supported | **Downloads & batch → Smart Downloader** |

Local media editing works offline after setup. Online downloads need internet access and platform availability can change. Download only media you are authorized to obtain.

### Offline reference and editing tools

Hover over the sidebar icons to find the studios. Add a local file, run an action,
then use **View exports** to open the result. The local queue is shared across
workspaces.

| Workspace | Start here |
| --- | --- |
| **Video Analyzer** | Analyze a reference with the default cut threshold. Inspect estimated scenes, camera motion, palettes and audio, or select package outputs before running. Edit a scene's start or end before exporting it. |
| **Color Studio** | Add a video to see a silent live preview. Play, pause or seek while adjusting the grade, and drag the comparison slider between the original and graded image. **Save comparison** and **Save preview clip** create separate files. Full exports keep the source resolution. |
| **Storyboard Studio** | Choose a grid and export format. Enable scene boundaries for scene-based pages, or use **Extract frame** for a full-resolution timestamped image. |
| **Caption Studio** | Import captions or enter cue text and timestamps, then choose a preset. Export SRT, VTT, ASS, or burn the captions into a video. Word animation timings are estimates. |
| **Prompt Builder** | Choose a template and enter your own descriptions. Measurements come from the reference and the app does not infer subjects or settings. |
| **Media Toolbox** | Choose an operation for the queued files. Merge and sequence tools use queue order, and the numbering tool makes copies. |

**Settings → Offline processing mode** controls video sampling and worker threads.
Lite is the default. Analyzer sampling may be overridden for fast cuts. **Cancel
job** stops local processing and keeps exports that have already completed.
The six offline workspaces use FFmpeg, FFprobe, Qt and Python's standard library.
The older optional speech-to-text and vocal separation features have separate
external engine requirements.

### MP3 and transcripts

For local media, open **Dashboard → Add local files**, select an action, and click
**Export**. Use **Open** or **Read transcript** under **Exported files** to access
the result from the app.

In **Downloads & batch**, queue a supported link or add a local video, then select
**MP3 + transcript** in that section. The app saves a 320 kbps MP3 and a matching
UTF-8 `.txt` file in the output folder. Link exports use a separate subfolder per download.
The first transcription downloads a multilingual speech model. Transcription runs
locally and automatically detects the spoken language.

Install the optional engine once from the project folder with
`.venv\Scripts\python -m pip install faster-whisper` (source) or
`python -m pip install faster-whisper` with Python on PATH (Windows executable).
If transcription fails, the MP3 is still available and Activity shows the error.

## Try the sample video and music

1. Open **Add audio to video** from the icon sidebar, then click **Load sample files** to load the included four-second video and music track.
2. Select **Replace original sound** to hear the new track by itself, or **Keep original sound and mix both** to hear both tracks.
3. Click **Save new video**, then **Open folder** to find the exported MP4.

To edit your own files, open **Add audio to video** and use **Choose video** and **Choose audio**. Catpops saves a new file in the selected output folder.

## Screenshots

### Windows dashboard and quick-start options

![Catpops Media Studio Pro Windows dashboard with shortcuts to add audio, try sample files, and open batch downloads](docs/screenshots/catpops-media-studio-windows-dashboard.png)

### Replace video audio or mix in a new track

![Catpops Media Studio Pro audio replacement editor with sample MP4 and WAV files loaded and Replace original sound selected](docs/screenshots/add-audio-to-video-windows.png)

## Project status

Catpops application code is licensed under [GPL-3.0-or-later](LICENSE). Bundled components retain their own licenses. Advanced AI, Adobe editing workflows, and signed updates are tracked in the [implementation plan](IMPLEMENTATION_PLAN.md). See the [third-party notices](THIRD_PARTY_NOTICES.txt) and [distribution guide](docs/DISTRIBUTION.md) before sharing a binary build.
