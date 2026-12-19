# Live view of Ultron's UI night shift: progress lines from Ultron's log, plus whatever the
# crew (Gemini CLI) is printing right now. Close the window (or Ctrl+C) to stop watching.
$log  = Join-Path $env:USERPROFILE "Documents\VoiceDive\logs\voicedive.log"
$live = Join-Path $env:USERPROFILE "Documents\VoiceDive\crew\live-gemini.log"
$host.UI.RawUI.WindowTitle = "Ultron - night shift (live)"
Write-Host "Ultron night shift - live view" -ForegroundColor Magenta
$seenLive = 0
Get-Content -LiteralPath $log -Tail 0 -Wait -Encoding UTF8 | ForEach-Object {
    if ($_ -match "PROGRESS|UI NIGHT|CREW|LEARN|IDLE") {
        $line = $_ -replace '^\d\d:\d\d:\d\d INFO ', ''
        Write-Host ("{0:HH:mm:ss}  {1}" -f (Get-Date), $line) -ForegroundColor Cyan
    }
    if (Test-Path $live) {
        $lines = Get-Content -LiteralPath $live -Encoding UTF8
        if ($lines.Count -gt $seenLive) {
            $lines[$seenLive..($lines.Count - 1)] | ForEach-Object { Write-Host "    gemini> $_" -ForegroundColor Gray }
            $seenLive = $lines.Count
        }
    }
}
