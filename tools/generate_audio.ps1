$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$jobs = Get-Content -LiteralPath (Join-Path $projectRoot 'dataset\audio-jobs.json') -Raw | ConvertFrom-Json
$outputPath = Join-Path $projectRoot 'runtime\tts'
New-Item -ItemType Directory -Path $outputPath -Force | Out-Null
$voice = New-Object -ComObject SAPI.SpVoice
$voices = $voice.GetVoices()
if ($voices.Count -eq 0) { throw 'No local synthetic speech voice is installed.' }
$voice.Voice = $voices.Item(0)
$voice.Rate = 0
foreach ($job in $jobs) {
    for ($index = 0; $index -lt $job.segments.Count; $index++) {
        $audioFile = Join-Path $outputPath ($job.slug + '-' + $index + '.wav')
        $stream = New-Object -ComObject SAPI.SpFileStream
        $stream.Open($audioFile, 3, $false)
        $voice.AudioOutputStream = $stream
        [void]$voice.Speak([string]$job.segments[$index])
        $stream.Close()
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($stream)
    }
}
[void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($voice)
Write-Output 'Generated synthetic speech chunks without recording a real person.'
