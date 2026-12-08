# Build the standalone Windows installer

The standalone setup installs Catpops Media Studio Pro for the current Windows user. The installer includes Python, FFmpeg, FFprobe, and Deno. The agreement is read from [INSTALLATION_AGREEMENT.txt](../installer/INSTALLATION_AGREEMENT.txt) at build time, so setup can display it offline without contacting GitHub.

## Build inputs

- The development environment from the [installation guide](INSTALLATION.md)
- An extracted FFmpeg Windows package containing `bin\ffmpeg.exe`, `bin\ffprobe.exe`, and its license file `LICENSE`
- A 64-bit Deno executable and the license file for that exact version
- The NSIS compiler, `makensis.exe`

From the repo root, run the following with paths to the reviewed build inputs.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build_standalone.ps1 `
  -FFmpegRoot C:\BuildTools\ffmpeg `
  -DenoExecutable C:\BuildTools\deno\deno.exe `
  -DenoLicense C:\BuildTools\deno\LICENSE.md `
  -MakeNsis "C:\Program Files (x86)\NSIS\makensis.exe"
```

The temporary execution-policy setting applies only to that PowerShell process. The script runs PyInstaller using `CatpopsMediaStudio.spec`, copies `LICENSE`, `THIRD_PARTY_NOTICES.txt`, `INSTALLATION_AGREEMENT.txt`, Python/FFmpeg/Deno/NSIS and locked package licenses into `third-party-licenses/`, generates `BUNDLED_COMPONENTS.txt` with exact engine versions and SHA-256 hashes, runs `--verify-bundle` on the frozen executable, builds `dist\standalone\CatpopsMediaStudio_Standalone_Setup.exe`, and prints its SHA-256. Vendor executables remain outside Git.

## Validate the package

1. On 64-bit Windows, open the standalone Setup EXE and check that the agreement appears before installation.
2. Open Catpops from the Start menu and test **Add audio to video → Load sample files** (and **Dashboard → Export media** with a local sample file).
3. To check that system-installed media tools are unnecessary, run the installed EXE with a Windows-only PATH and pass `--verify-bundle`. It checks the bundled Deno version, exports the sample with bundled FFmpeg, verifies audio output with FFprobe, and runs the offline video/audio analyzer across sampled frames. Exit code `0` means the check passed.
4. Check that uninstall removes installed app files (`LICENSE`, `THIRD_PARTY_NOTICES.txt`, `INSTALLATION_AGREEMENT.txt`, `BUNDLED_COMPONENTS.txt`, `engines/`, `third-party-licenses/`, `_internal/`) and keeps user exports and preferences.

## Before public redistribution

The [GPL-3.0-or-later application license](../LICENSE) applies to the Catpops code. It does not replace the license of Python, Qt for Python, the downloader, FFmpeg, Deno, NSIS, or their dependencies. Optional engines (`faster-whisper` and `demucs`) and heavy ML stacks are excluded in [CatpopsMediaStudio.spec](../CatpopsMediaStudio.spec) and are not bundled.

- Preserve upstream notices and include the exact corresponding source and build material required by each component's license. Record the versions and checksums from the package, and publish the corresponding source alongside the binary wherever the applicable license requires it.
- For the Gyan FFmpeg build, confirm the source and build inputs for the exact packaged version and every enabled library. An upstream FFmpeg source tarball alone does not establish correspondence to a particular third-party build.
- Confirm the Qt/PySide licensing route (`PySide6-Essentials` / `shiboken6`) and obligations for the exact bundled modules. Review the Deno and Python third-party dependency notices in addition to their principal license files.
- Check icon and branding rights for the intended distribution, run the installer on a clean Windows machine, and arrange Authenticode signing if distributing a signed product.

This repository does not publish a binary release or a verified third-party corresponding-source bundle. The generated standalone Setup EXE is an unsigned development build for evaluation. See the [third-party notices](../THIRD_PARTY_NOTICES.txt) and upstream terms. [GNU GPLv3](https://www.gnu.org/licenses/gpl-3.0.en.html) · [FFmpeg licensing](https://www.ffmpeg.org/legal.html) · [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html) · [NSIS licensing](https://nsis.sourceforge.io/License)
