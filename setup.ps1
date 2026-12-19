# Sets up VoiceDive in this folder. Safe to run again: it skips what's already done.
#   powershell -ExecutionPolicy Bypass -File setup.ps1
#   ...add -Desktop for a desktop shortcut, -Wake to start the "Hey Ultron" listener with Windows
param([switch]$Desktop, [switch]$Wake, [switch]$SkipDownloads)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

function Get-Checked([string]$Url, [string]$Dest, [string]$Sha256) {
    if ((Test-Path $Dest) -and (Get-FileHash $Dest -Algorithm SHA256).Hash -eq $Sha256) { "  ok  $Dest"; return }
    New-Item -ItemType Directory -Force (Split-Path $Dest) | Out-Null
    "  downloading $Dest"
    $tmp = "$Dest.part"
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -Uri $Url -OutFile $tmp -UseBasicParsing
    if ((Get-FileHash $tmp -Algorithm SHA256).Hash -ne $Sha256) {
        Remove-Item $tmp; throw "$Dest did not match its expected checksum, so it was not kept."
    }
    Move-Item -Force $tmp $Dest
}

"1/4 Python environment"
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Install Python 3.13 from python.org first (it includes the py launcher).' }
    & py -3.13 -m venv .venv
    if ($LASTEXITCODE) { throw 'Python 3.13 is needed. Install it from python.org, then run this again.' }
}
& .\.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE) { throw 'Installing the Python packages failed (see above).' }

"2/4 Voice model and font"
if ($SkipDownloads) { "  skipped" } else {
    Get-Checked 'https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/f0c48c298fd835726c27956a5d617bad7115627e/voxceleb_resnet34_LM.onnx' `
        'models\voxceleb_resnet34_LM.onnx' '7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068'
    Get-Checked 'https://raw.githubusercontent.com/rsms/inter/e3a3d4c57d5ecc01453a575621882a384c1995a3/docs/font-files/InterVariable.ttf' `
        'fonts\InterVariable.ttf' '4989b125924991b90d05b2d16e0e388c48f7d5bb8b30539bbf9c755278d0ccaf'
}

"3/4 Settings"
if (Test-Path '.env') { "  ok  .env" } else { Copy-Item '.env.example' '.env'; "  created .env - open it and add your GEMINI_API_KEY" }

"4/4 Shortcuts"
$shell = New-Object -ComObject WScript.Shell
if ($Desktop) {
    $s = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'VoiceDive.lnk'))
    $s.TargetPath = "$PSScriptRoot\.venv\Scripts\pythonw.exe"; $s.Arguments = 'app.py'
    $s.WorkingDirectory = $PSScriptRoot; $s.Save(); "  desktop shortcut added"
}
if ($Wake) {
    $s = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Startup')) 'Hey Ultron.lnk'))
    $s.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $s.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSScriptRoot\wake.ps1`""
    $s.WindowStyle = 7; $s.WorkingDirectory = $PSScriptRoot; $s.Save(); "  'Hey Ultron' listener will start at sign-in"
}
if (-not ($Desktop -or $Wake)) { "  none asked for (-Desktop, -Wake)" }
if (-not (Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Gyan.FFmpeg*" -ErrorAction SilentlyContinue) -and -not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    "Note: FFmpeg isn't installed, so you'll get the simpler orb. For the Opal orb: winget install Gyan.FFmpeg"
}
"Done. Start it with voicedive.bat"
