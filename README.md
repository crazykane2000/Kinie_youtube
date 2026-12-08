# Catpops Media Studio Pro

**A Windows desktop app for adding audio to video, extracting audio and local speech transcripts, downloading media, and running offline editing tools.** Use it to replace or mix sound in an MP4, bulk-extract audio, grade video with a live split comparison preview, build storyboards, edit and burn captions, or analyze scenes locally without an account or paid API.

[Windows installation guide](docs/INSTALLATION.md) · [Try the included samples](#try-the-sample-video-and-music) · [Screenshots](#screenshots) · [License](#license-and-project-status)

## Windows quick start

1. On GitHub, select **Code → Download ZIP** and extract the ZIP to a folder.
2. Install **64-bit Python 3.14**, then run `setup.bat` in the extracted folder.
3. Open a fresh terminal if setup installed FFmpeg or Deno. Double-click `run.bat` to launch.

The [installation guide](docs/INSTALLATION.md) covers official downloads, dependency checks, common fixes, and how to build the Windows EXE or installer. GitHub's **Download ZIP** contains the source code.

## One-file Windows installer

The project can build `CatpopsMediaStudio_Standalone_Setup.exe` with Python, FFmpeg, FFprobe, and Deno included. Setup displays the [installation agreement](installer/INSTALLATION_AGREEMENT.txt) before installing and bundles `LICENSE`, `THIRD_PARTY_NOTICES.txt`, `BUNDLED_COMPONENTS.txt`, and `third-party-licenses/`. See the [distribution guide](docs/DISTRIBUTION.md) for build steps, verification, and redistribution requirements.

## What you can do

| Task | Workspace |
| --- | --- |
| Export local files (`MP3 + transcript`, `Export MP3`, `Export WAV`, `Compress video to MP4`, `Mute video`) and open outputs or read transcripts in-app | **Dashboard** |
| Add music or a voiceover to a video, mute the original audio, or mix both tracks | **Add audio to video** |
| Paste multiple media URLs and download video (with optional subtitles), audio, or `MP3 + transcript` where supported | **Downloads & batch → Online links** |
| Batch-extract audio (WAV, MP3, FLAC, AAC), export MP4 / silent video / audio + silent video, run `MP3 + transcript`, or run optional AI vocal separation | **Downloads & batch → Local media** |
| Trim, compress, resize, rotate, export a GIF, or capture the first frame | **Video Studio** |
| Trim, normalize loudness, fade in, convert to mono, or export audio | **Audio Studio** |
| Convert images to PNG, JPEG, or WebP and resize or strip metadata | **Image Studio** |

Local media editing works offline after setup. Online downloads need internet access and platform availability can change. Download only media you are authorized to obtain. Press `Ctrl+K` anywhere in the app to jump between workspaces via the command palette.

### Offline reference and editing tools

Hover over the sidebar icons to open the six offline workspaces. Add local files, run an action, and use **View exports** to jump back to your exported files. The local file queue is shared across workspaces.

| Workspace | What it does |
| --- | --- |
| **Video Analyzer** | Detect scenes with an adjustable cut threshold and sampling FPS, inspect estimated camera motion, color palettes, and audio waveform/tempo, edit scene start/end times, track a selected region, or export JSON, CSV, HTML, storyboard PDF, prompt templates, frames, and scene clips. |
| **Color Studio** | Load a video for a silent live preview with a draggable **Before / After** comparison slider. Choose from 25 grading presets, adjust exposure, tone, temperature, vignette, grain, or `.cube` LUTs, match a reference image, or export a comparison image, preview clip, full-resolution graded video, or 3D `.cube` LUT. |
| **Storyboard Studio** | Generate PNG, JPG, PDF, or HTML contact sheets with configurable grid size, frame position, and optional scene-boundary sampling, or extract an original-resolution frame at any timestamp. |
| **Caption Studio** | Import SRT, VTT, ASS, or plain text, extract embedded subtitles, edit cues (find/replace, split, merge, shift timing), choose animation presets and typography, and export SRT/VTT/ASS, preview animations, or burn captions into video. Word animation timings are estimates. |
| **Prompt Builder** | Fill structured scene/subject/lighting fields and combine them with Video Analyzer measurements to export formatted prompts (`txt`, `md`, `json`) for supported video generators without inferring unseen subjects. |
| **Media Toolbox** | Batch social resize (`9:16`, `16:9`, `4:5`, `1:1`, custom), speed change, reverse, metadata strip/viewer, silence removal, audio equalizer/fades, GIF to video, black/freeze/blur diagnostics, split clips, merge video/audio, image sequences, and numbered copies. |

**Settings** lets you switch between **Light** and **Dark** themes, toggle the sidebar, and choose **Offline processing mode** (`Lite`, `Balanced`, or `Professional`) to control video sampling and worker threads. **Cancel job** stops local processing while keeping already completed exports. The six offline workspaces use FFmpeg, FFprobe, Qt, and Python's standard library.

### MP3 and transcripts

For local media, open **Dashboard**, add files, select **MP3 + transcript**, and click **Export** (or use **MP3 + transcript** in **Downloads & batch** for links or local files). Click **Open** or **Read transcript** under **Exported files** to view the result inside the app.

The app saves a 320 kbps MP3 and a matching UTF-8 `.txt` transcript in the output folder (link exports use a separate subfolder per download). Transcription runs locally via the optional `faster-whisper` engine and automatically detects the spoken language; the first run downloads the `small` speech model.

Install the optional transcription engine once from the project folder:

- From source: `.venv\Scripts\python -m pip install faster-whisper`
- With the Windows executable (`python` on PATH): `python -m pip install faster-whisper`

If transcription fails or `faster-whisper` is not installed, the MP3 is still saved and **Activity** shows the error.

## Try the sample video and music

1. Open **Add audio to video** from the icon sidebar, then click **Load sample files** to load the included four-second sample video and music track.
2. Select **Replace original sound** to hear the new track by itself, or **Keep original sound and mix both** to hear both tracks.
3. Click **Save new video**, then **Open folder** (or **View exports**) to inspect the exported MP4.

To edit your own files, use **Choose video** and **Choose audio**. Catpops saves a new file in the selected **Save to** folder without modifying your originals.

## Screenshots

### Dashboard — quick local exports and in-app transcript reader

![Catpops Media Studio Pro Dashboard showing queued sample video, MP3 + transcript export action, and Exported files list](docs/screenshots/catpops-media-studio-windows-dashboard.png)

### Add audio to video — replace or mix soundtracks

![Catpops Media Studio Pro Add audio to video workspace with sample MP4 and WAV files loaded and Replace original sound selected](docs/screenshots/add-audio-to-video-windows.png)

### Color Studio — live Before / After split preview and grading controls

![Color Studio showing the live Before and After split on the sample video, with grading presets and adjustment controls](docs/screenshots/color-studio-live-preview-windows.png)

### Video Analyzer — scene estimates and reference reports

![Video Analyzer showing three detected scenes from a generated sample, color palettes, an audio waveform, and reference package export options](docs/screenshots/video-analyzer-windows.png)

### Downloads & batch — online links and batch local media exports

![Catpops Media Studio Pro Downloads and batch workspace showing queued link badge, resolution and audio format selectors, and local batch export actions](docs/screenshots/downloads-and-batch-windows.png)

## License and project status

Catpops application code is licensed under the **GNU General Public License v3.0 or later** ([GPL-3.0-or-later](LICENSE)). First-party Python files use the SPDX identifier `GPL-3.0-or-later`. Bundled and optional third-party components retain their own licenses.

- Review [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) for the full dependency and optional-engine inventory.
- Review [docs/DISTRIBUTION.md](docs/DISTRIBUTION.md) and [installer/INSTALLATION_AGREEMENT.txt](installer/INSTALLATION_AGREEMENT.txt) before building or sharing a binary package.
- Future roadmap items (expanded AI workflows, Adobe integration, and signed updates) are tracked in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).
