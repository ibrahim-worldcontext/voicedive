# "Hey Ultron" wake listener.
# Runs quietly in the background. While Ultron is closed it listens (offline, with Windows' own
# speech recognizer) for "hey Ultron" / "okay Ultron" / "wake up Ultron" and opens Ultron.
# While Ultron is running it does nothing, so the two never fight over your voice.
param(
    [double]$MinConfidence = 0.60,
    [string]$TestWav = ""          # for testing: recognise this WAV file once and exit
)
Add-Type -AssemblyName System.Speech
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$logFile = Join-Path $env:USERPROFILE "Documents\VoiceDive\logs\wake.log"
New-Item -ItemType Directory -Force (Split-Path $logFile) | Out-Null
function Write-WakeLog([string]$msg) { Add-Content -Path $logFile -Value ("{0:HH:mm:ss} {1}" -f (Get-Date), $msg) -Encoding utf8 }

function New-WakeEngine {
    $eng = New-Object System.Speech.Recognition.SpeechRecognitionEngine([Globalization.CultureInfo]'en-US')
    $phrases = New-Object System.Speech.Recognition.Choices
    $phrases.Add([string[]]@('hey ultron', 'okay ultron', 'ok ultron', 'wake up ultron', 'ultron wake up'))
    $gb = New-Object System.Speech.Recognition.GrammarBuilder
    $gb.Append($phrases)
    $eng.LoadGrammar((New-Object System.Speech.Recognition.Grammar($gb)))
    return $eng
}

if ($TestWav) {
    $eng = New-WakeEngine
    $eng.SetInputToWaveFile($TestWav)
    $r = $eng.Recognize()
    if ($r) { "heard '{0}' confidence {1:N2}" -f $r.Text, $r.Confidence } else { "heard nothing" }
    exit
}

# only one listener at a time
$mutex = New-Object System.Threading.Mutex($false, "Global\VoiceDiveWakeListener")
if (-not $mutex.WaitOne(0)) { exit }

function Test-UltronRunning {
    [bool](Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
        Where-Object { $_.CommandLine -match 'voicedive\\\.venv.*app\.py' })
}

$eng = New-WakeEngine
$eng.SetInputToDefaultAudioDevice()
Write-WakeLog "listener started"
while ($true) {
    if (Test-UltronRunning) { Start-Sleep -Seconds 3; continue }
    try {
        $r = $eng.Recognize([TimeSpan]::FromSeconds(5))
    } catch {
        Write-WakeLog ("mic problem: " + $_.Exception.Message)
        Start-Sleep -Seconds 3
        try { $eng.Dispose() } catch {}
        $eng = New-WakeEngine
        try { $eng.SetInputToDefaultAudioDevice() } catch {}
        continue
    }
    $near = $r -and $r.Confidence -ge 0.45 -and $r.Confidence -lt $MinConfidence
    $again = $near -and $lastNear -and ((Get-Date) - $lastNear).TotalSeconds -lt 8
    if ($near) { $lastNear = Get-Date }
    if ($r -and ($r.Confidence -ge $MinConfidence -or $again)) {
        $lastNear = $null
        Write-WakeLog ("heard '{0}' ({1:N2}) -> opening Ultron" -f $r.Text, $r.Confidence)
        Start-Process -FilePath (Join-Path $dir ".venv\Scripts\pythonw.exe") -WorkingDirectory $dir `
            -ArgumentList 'app.py', '--wake', '--prompt', '"The Boss just woke you with: hey Ultron. Greet him in one short line."'
        Start-Sleep -Seconds 10
    } elseif ($r) {
        Write-WakeLog ("ignored '{0}' ({1:N2})" -f $r.Text, $r.Confidence)
    }
}
