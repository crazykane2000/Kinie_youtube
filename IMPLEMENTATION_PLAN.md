# Implementation plan

| Phase | Deliverables | Current development status |
| --- | --- | --- |
| 1. Core desktop | Workspace navigation, URL batches, local extraction, video processing, local preferences and history | Desktop foundation implemented. Live downloader metadata, playlist selection, download controls and detailed history remain. |
| 2. Production workflows | Resizing, timeline operations, storyboard, projects, cancellable global queue and reusable presets | Batch video/audio/image presets and two fit sizes implemented. Storyboards, projects, queue cancellation and custom presets remain. |
| 3. Local audio AI | Maintained stem separation, audio enhancement, Faster Whisper, subtitles and model management | Existing optional two-stem Demucs command retained. Model lifecycle, cleaning, transcription and subtitle editing remain. |
| 4. Local image and video AI | Upscaling, denoising, matting and comparison previews | Standard batch image presets implemented. AI effects, GPU validation, alpha-video export and comparison remain. |
| 5. Distribution and editors | After Effects project preparation, Windows packages, attribution and verified updates | PyInstaller spec and Inno Setup definition implemented. Adobe workflows, signed automatic updates, release branding and commercial license review remain. |

Each phase must preserve single and batch downloads, removable link badges, media imports, audio extraction, and user-selected output locations. Verify media exports with generated or authorized sample files, verify GUI entry points, and test Windows release packages on clean machines before publishing.
