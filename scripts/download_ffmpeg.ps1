# Downloads ffmpeg and ffprobe static binaries into bin/
# Source: https://www.gyan.dev/ffmpeg/builds/ (essentials build)

$ErrorActionPreference = "Stop"

$BinDir = Join-Path $PSScriptRoot "..\bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

$ZipUrl  = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
$ZipPath = Join-Path $env:TEMP "ffmpeg-essentials.zip"

Write-Host "Downloading ffmpeg essentials build..."
Invoke-WebRequest -Uri $ZipUrl -OutFile $ZipPath -UseBasicParsing

Write-Host "Extracting..."
$ExtractDir = Join-Path $env:TEMP "ffmpeg-extract"
if (Test-Path $ExtractDir) { Remove-Item $ExtractDir -Recurse -Force }
Expand-Archive -Path $ZipPath -DestinationPath $ExtractDir

$BinSource = Get-ChildItem -Path $ExtractDir -Recurse -Filter "bin" -Directory | Select-Object -First 1
if (-not $BinSource) { throw "Could not locate bin/ directory inside the zip." }

foreach ($exe in @("ffmpeg.exe", "ffprobe.exe")) {
    $src = Join-Path $BinSource.FullName $exe
    $dst = Join-Path $BinDir $exe
    Copy-Item -Path $src -Destination $dst -Force
    Write-Host "Copied $exe -> $dst"
}

Remove-Item $ZipPath -Force
Remove-Item $ExtractDir -Recurse -Force

Write-Host ""
Write-Host "Done. ffmpeg and ffprobe are in: $BinDir"
