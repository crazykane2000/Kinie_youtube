param(
    [Parameter(Mandatory)] [string] $FFmpegRoot,
    [Parameter(Mandatory)] [string] $DenoExecutable,
    [Parameter(Mandatory)] [string] $DenoLicense,
    [Parameter(Mandatory)] [string] $MakeNsis
)

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$FFmpegRoot = (Resolve-Path -LiteralPath $FFmpegRoot).Path
$DenoExecutable = (Resolve-Path -LiteralPath $DenoExecutable).Path
$DenoLicense = (Resolve-Path -LiteralPath $DenoLicense).Path
$MakeNsis = (Resolve-Path -LiteralPath $MakeNsis).Path
$ffmpeg = (Resolve-Path -LiteralPath (Join-Path $FFmpegRoot 'bin/ffmpeg.exe')).Path
$ffprobe = (Resolve-Path -LiteralPath (Join-Path $FFmpegRoot 'bin/ffprobe.exe')).Path
$ffmpegLicense = (Resolve-Path -LiteralPath (Join-Path $FFmpegRoot 'LICENSE')).Path
$python = Join-Path $project '.venv/Scripts/python.exe'
$destination = Join-Path $project 'dist/standalone'
$build = Join-Path $destination 'CatpopsMediaStudio'
$setup = Join-Path $destination 'CatpopsMediaStudio_Standalone_Setup.exe'

Push-Location $project
try {
    & $python -m PyInstaller --noconfirm --distpath $destination --workpath 'build/standalone' CatpopsMediaStudio.spec
    if ($LASTEXITCODE) { throw 'PyInstaller failed.' }

    $engines = (New-Item -ItemType Directory -Force (Join-Path $build 'engines')).FullName
    $licenses = (New-Item -ItemType Directory -Force (Join-Path $build 'third-party-licenses')).FullName
    Copy-Item -LiteralPath $ffmpeg, $ffprobe -Destination $engines
    Copy-Item -LiteralPath $DenoExecutable -Destination (Join-Path $engines 'deno.exe')
    Copy-Item -LiteralPath $ffmpegLicense -Destination (Join-Path $licenses 'FFmpeg.txt')
    Copy-Item -LiteralPath $DenoLicense -Destination (Join-Path $licenses 'Deno.txt')
    $pythonHome = (& $python -c 'import sys; print(sys.base_prefix)').Trim()
    $pythonLicense = Join-Path $pythonHome 'LICENSE.txt'
    if (Test-Path -LiteralPath $pythonLicense) {
        Copy-Item -LiteralPath $pythonLicense -Destination (Join-Path $licenses 'Python.txt')
    }
    Get-ChildItem -Directory -Path (Join-Path $project '.venv/Lib/site-packages') -Filter '*.dist-info' | ForEach-Object {
        $metadata = $_
        $componentLicense = Join-Path $metadata.FullName 'licenses'
        if (Test-Path -LiteralPath $componentLicense) {
            Copy-Item -LiteralPath $componentLicense -Destination (Join-Path $licenses $metadata.BaseName) -Recurse
        }
    }
    $nsisLicense = Join-Path (Split-Path -Parent $MakeNsis) 'COPYING'
    if (Test-Path -LiteralPath $nsisLicense) {
        Copy-Item -LiteralPath $nsisLicense -Destination (Join-Path $licenses 'NSIS.txt')
    }
    Copy-Item -LiteralPath 'LICENSE','THIRD_PARTY_NOTICES.txt','installer/INSTALLATION_AGREEMENT.txt' -Destination $build

    $inventory = foreach ($name in 'ffmpeg', 'ffprobe', 'deno') {
        $binary = Join-Path $engines "$name.exe"
        $versionOption = if ($name -eq 'deno') { '--version' } else { '-version' }
        $version = & $binary $versionOption
        if ($LASTEXITCODE) { throw "$name could not start." }
        "$name.exe SHA-256: $((Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash)"
        $version
        ''
    }
    $inventory | Set-Content -Encoding utf8 (Join-Path $build 'BUNDLED_COMPONENTS.txt')
    & $MakeNsis "/DAPP_BUILD_DIR=$build" "/DSETUP_EXE=$setup" 'installer/CatpopsStandalone.nsi'
    if ($LASTEXITCODE) { throw 'NSIS failed.' }
    Get-FileHash -LiteralPath $setup -Algorithm SHA256
} finally {
    Pop-Location
}
