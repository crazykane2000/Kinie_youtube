param(
    [Parameter(Mandatory)] [string] $FFmpegRoot,
    [Parameter(Mandatory)] [string] $DenoExecutable,
    [Parameter(Mandatory)] [string] $DenoLicense,
    [Parameter(Mandatory)] [string] $MakeNsis,
    [string] $OutputRoot = 'dist/standalone'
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
$destination = if ([IO.Path]::IsPathRooted($OutputRoot)) {
    [IO.Path]::GetFullPath($OutputRoot)
} else {
    [IO.Path]::GetFullPath((Join-Path $project $OutputRoot))
}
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
    $lockedPackages = Get-Content -LiteralPath 'requirements-lock.txt' | ForEach-Object { (($_ -split '==')[0]) -replace '-', '_' }
    Get-ChildItem -Directory -Path (Join-Path $project '.venv/Lib/site-packages') -Filter '*.dist-info' | ForEach-Object {
        $metadata = $_
        if (($metadata.BaseName -split '-', 2)[0] -notin $lockedPackages) { return }
        $componentLicense = Join-Path $metadata.FullName 'licenses'
        $packageDestination = Join-Path $licenses $metadata.BaseName
        if (Test-Path -LiteralPath $componentLicense) {
            Copy-Item -LiteralPath $componentLicense -Destination $packageDestination -Recurse
        }
        $rootLicenses = @(Get-ChildItem -LiteralPath $metadata.FullName -File |
            Where-Object { $_.Name -match '^(license|copying|notice)(\.|$)' })
        if ($rootLicenses.Count) {
            New-Item -ItemType Directory -Force -Path $packageDestination | Out-Null
            Copy-Item -LiteralPath $rootLicenses.FullName -Destination $packageDestination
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
    $bundleTest = Start-Process -FilePath (Join-Path $build 'CatpopsMediaStudio.exe') -ArgumentList '--verify-bundle' -WindowStyle Hidden -Wait -PassThru
    if ($bundleTest.ExitCode) { throw "Bundled offline smoke test failed ($($bundleTest.ExitCode))." }
    & $MakeNsis "/DAPP_BUILD_DIR=$build" "/DSETUP_EXE=$setup" 'installer/CatpopsStandalone.nsi'
    if ($LASTEXITCODE) { throw 'NSIS failed.' }
    Get-FileHash -LiteralPath $setup -Algorithm SHA256
} finally {
    Pop-Location
}
