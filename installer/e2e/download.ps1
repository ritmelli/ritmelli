# Baixa of installer\msys2.ps1 against a server of this script, which gives each case its own answers: how many times
# it asks, the file it gives and the error it ends with. The waits are a fifth of the real ones, and as many. The files
# go to a new folder in the temp folder, which the finally removes.
# Usage, in the Windows PowerShell 5.1 of the build: download.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. "$PSScriptRoot\..\msys2.ps1"
$WAITS = @($WAITS | ForEach-Object { $_ / 5 })
$ANSWER = 2

$server = {
  param($listener, $replies, $asked)
  $ErrorActionPreference = 'Stop'
  $ok = "HTTP/1.1 200 OK`r`nContent-Length: 14`r`nConnection: close`r`n`r`n"
  function Send($text) { $bytes = [Text.Encoding]::ASCII.GetBytes($text); $stream.Write($bytes, 0, $bytes.Length) }
  while ($true) {
    $client = $listener.AcceptTcpClient()
    try {
      $stream = $client.GetStream()
      $reader = [IO.StreamReader]::new($stream)
      $case = $reader.ReadLine().Split('/')[1]
      while ($reader.ReadLine()) { }
      $null = $asked.Add($case)
      switch ($replies[$case][@($asked -eq $case).Count - 1]) {
        'whole' { Send "${ok}the whole file" }
        'other' { Send "${ok}the other file" }
        'half' { Send "${ok}the who" }
        'slow' { Send "${ok}the who"; Start-Sleep 3; Send 'le file' }
        'late' { Start-Sleep 3; Send "${ok}the whole file" }
        'head' { Send 'HTTP/1.1 200' }
        default { Send "HTTP/1.1 $_ No`r`nContent-Length: 2`r`nConnection: close`r`n`r`nNo" }
      }
    } catch { } finally { $client.Close() }   # the client of a late answer is gone
  }
}

# $Asks: the requests the server must get. $Fails: a part of the error, when the download must fail.
function Assert-Download([string]$Case, [object[]]$Reply, [int]$Asks, [string]$Fails, [string]$To = $folder) {
  $replies[$Case] = $Reply
  $said, $file = '', $null
  $clock = [Diagnostics.Stopwatch]::StartNew()
  try { $file = Baixa @{ Url = "$url/$Case/$Case.bin"; Sha = $sha } $To } catch { $said = $_.Exception.Message }
  $seconds = $clock.Elapsed.TotalSeconds
  $got = @($asked -eq $Case).Count
  $least = ($WAITS | Select-Object -First ($Asks - 1) | Measure-Object -Sum).Sum
  $ends = if ($Fails) { $said -match $Fails } else { -not $said -and (Get-Content $file -Raw) -eq 'the whole file' }
  $ok = $ends -and $got -eq $Asks -and $seconds -ge $least - 0.1
  "[$(if ($ok) { 'ok' } else { 'FAILED' })] $Case ($Reply): $got requests of $Asks, in $([math]::Round($seconds, 1)) s. $said"
  if (-not $ok) { $script:failed += $Case }
}

$failed = @()
$sha = '820480309f460664c2771eedec77663260b7da322f7d11f8b2fff2691e778242'   # of 'the whole file'
$replies, $asked = [hashtable]::Synchronized(@{}), [Collections.ArrayList]::Synchronized([Collections.ArrayList]::new())
$folder = Join-Path ([IO.Path]::GetTempPath()) "ritmelli-download-$PID"
$null = New-Item -ItemType Directory $folder
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$shell = [powershell]::Create().AddScript($server).AddArgument($listener).AddArgument($replies).AddArgument($asked)
try {
  $listener.Start()
  $url = "http://127.0.0.1:$($listener.LocalEndpoint.Port)"
  $null = $shell.BeginInvoke()
  Assert-Download busy (503, 503, 'whole') 3
  Assert-Download down (503, 503, 503, 'whole') 3 '503'
  Assert-Download limited (429, 'whole') 2
  Assert-Download missing (404, 'whole') 1 '404'
  Assert-Download cut ('half', 'whole') 2
  Assert-Download dropped ('head', 'whole') 2
  Assert-Download late ('late', 'whole') 2
  Assert-Download slow ('slow', 'whole') 1
  Assert-Download changed ('other', 'whole') 1 'veio com hash'
  Assert-Download disk ('whole', 'whole') 1 'nowhere' "$folder\nowhere"
} finally {
  $listener.Stop()
  $shell.Dispose()
  Remove-Item $folder -Recurse
}
if ($failed) { throw "failed: $($failed -join ', ')" }
