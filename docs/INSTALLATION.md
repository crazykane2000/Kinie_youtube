# Install Catpops Media Studio Pro on Windows

This guide covers running the source on **64-bit Windows** and building a portable executable. The development setup and dependency lock were tested with **64-bit Python 3.14** on Windows 11.

## 1. Download the app source

1. On the [GitHub repository](https://github.com/crazykane2000/Kinie_youtube), select **Code → Download ZIP**.
2. Right-click the ZIP and select **Extract All**.
3. Open the extracted folder containing `setup.bat` and `run.bat`.

If you use Git, you can clone the repository instead.

```powershell
git clone https://github.com/crazykane2000/Kinie_youtube.git
cd Kinie_youtube
```

## 2. Install Python and media dependencies

Install 64-bit Python 3.14. Make sure `python --version` works in a new PowerShell window. [Python downloads for Windows](https://www.python.org/downloads/windows/)

Run `setup.bat` from the project folder. It creates a local `.venv` and installs the Python packages. It also attempts to install FFmpeg and Deno through **Windows Package Manager** if they are missing.

- **FFmpeg and FFprobe** are used for local media editing and export. If the automatic install fails, install a Windows build that includes both executables and add its `bin` directory to your user PATH. [FFmpeg downloads](https://ffmpeg.org/download.html)
- **Deno** is used by the download engine for supported JavaScript challenges. If the automatic install fails, install Deno and add it to PATH. [Deno installation guide](https://docs.deno.com/runtime/getting_started/installation/)

Close and reopen PowerShell after installing dependencies, then run these checks.

```powershell
python --version
ffmpeg -version
ffprobe -version
deno --version
```

For a reproducible Python 3.14 setup, install the versions in the [dependency lock](../requirements-lock.txt) into the virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
```

## 3. Launch and test with the sample files

1. Double-click `run.bat` or run `.\run.bat` in PowerShell from the project folder.
2. Open **Add audio to video** from the icon sidebar and click **Load sample files**.
3. Leave **Replace original sound** selected and click **Save new video**.
4. Click **Open folder** (or **View exports**) and play `Sample video_with_audio.mp4`.

Use **Browse** next to **Save to** if you want to select a different output folder. To use **MP3 + transcript** locally, install the optional transcription engine once with `.\.venv\Scripts\python.exe -m pip install faster-whisper`.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| `python` is unrecognized | Reopen the terminal after installing Python and confirm the command points to Python 3.14. |
| The app closes quickly or reports a missing PySide6 module | Open PowerShell in the extracted folder, run `.\setup.bat`, then launch with `.\run.bat` so you can read any error messages. |
| FFmpeg or FFprobe cannot be found | Run both version checks above from a new terminal. Check your user PATH if either command fails. |
| A media link fails | Open **Activity** for details. Check the link, your internet connection, Deno, and whether the downloader supports that source. |
| Export finishes but the file is missing from view | Check the **Save to** path, then use **Open folder**. |

## Install from the standalone Setup EXE

If you received `CatpopsMediaStudio_Standalone_Setup.exe` from the publisher, open it, read the agreement, click **I Agree**, and finish installation. Open **Catpops Media Studio Pro** from the Start menu. This package includes Python, FFmpeg, FFprobe, and Deno. Online sources still require network access.

## Build a portable EXE or Windows installer

- Run `build.bat` after setup. Open `dist\CatpopsMediaStudio\CatpopsMediaStudio.exe` and keep the full directory together, including `_internal`.
- Run `build_installer.bat` with Inno Setup 6 available to create `dist\CatpopsMediaStudio_Setup.exe`. [Inno Setup downloads](https://jrsoftware.org/inno-setup/downloads)
- The portable EXE and the older `CatpopsMediaStudio_Setup.exe` include Python. Install FFmpeg, FFprobe, and Deno separately for those builds. To bundle them, use the [standalone NSIS build](DISTRIBUTION.md).

Before distributing a build, review the [GPL-3.0-or-later license](../LICENSE), [third-party notices](../THIRD_PARTY_NOTICES.txt), and [distribution guide](DISTRIBUTION.md).

## Run the automated checks

With FFmpeg and FFprobe available on PATH, run the following in the project folder.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

[Back to the README](../README.md)
