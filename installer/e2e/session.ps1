# A whole session in the installed app, with no one at it, as an administrator. It refuses a PC where Ritmelli is.
# The relay is session_relay.py, on port 443 of this PC: hosts points session.ritmelli.com here and Windows trusts a
# certificate made for this run, so the exe is the one people get. One session is offered, linked, given a volume, cut
# for 5 s, back by its resume and ended by end_session; the window closed ends a second one, and a third offer is
# declined. At its end, also when a step fails, it uninstalls Ritmelli and puts back hosts and what Windows trusts.
# %TEMP%\session-<pid> keeps the logs and the hosts of before, for a run that died.
# Usage, after uv sync, with openssl.exe in PATH: session.ps1 -Build <the folder with build-info.json and the setup>
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build)
$ErrorActionPreference = 'Stop'
# Get-Build, Install, the test hook, Get-Caps, Get-PcState, Get-SessionChild, Send-Command and, from
# crossing_photo.ps1, Invoke-Tool, Wait-Until, Get-WebView2, Invoke-Uninstall, $RitmelliKey and $LocalRoot
. "$PSScriptRoot\test_build.ps1"
$info, $setup = Get-Build $Build
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$work = (New-Item -ItemType Directory -Force (Join-Path $env:TEMP "session-$PID")).FullName
$app, $data = "$env:ProgramFiles\Ritmelli", "$work\Ritmelli"
$name, $pc = 'session.ritmelli.com', 'http://127.0.0.1:8799'
$hostsFile = "$env:SystemRoot\System32\drivers\etc\hosts"
$shown = (Get-Content -LiteralPath "$root\src\ritmelli\ports\session\session-v1.json" -Raw -Encoding UTF8 | ConvertFrom-Json).invite[0].body
$secrets = @{ $shown.place = 'the place' } # each text no log may hold, with what it is

function Wait-For([string]$What, [int]$Seconds, [scriptblock]$Done) {
  $got = Wait-Until $Seconds $Done
  if (-not $got) { $got = & $Done } # Wait-Until makes no try at the limit
  if (-not $got) { throw "not in $Seconds s: $What" }
  $got
}

function Invoke-Relay([string]$Control, $Body = @{}) {
  $told = Invoke-RestMethod "https://$name/control/$Control" -Method Post -ContentType 'application/json' -Body ($Body | ConvertTo-Json) -TimeoutSec 3
  if ($told.invite) { $secrets[$told.invite] = 'an invite' }
  if ($told.resume) { $secrets[$told.resume] = 'a resume' }
  $told
}

function Open-App {
  $script:opened = Start-Process -FilePath "$app\ritmelli.exe" -WorkingDirectory $app -PassThru
  $null = $opened.Handle
  $null = Wait-For 'the window of the app' 90 { $opened.Refresh(); $opened.MainWindowTitle -eq 'Ritmelli' }
  $script:token = Get-Content -LiteralPath "$data\remote-token" -Raw
  $secrets[$token] = 'a token'
}

function Close-App {
  if (-not $opened.CloseMainWindow()) { throw 'the window of the app took no close message' }
  $started = { $_.ParentProcessId -eq $opened.Id -or $_.ExecutablePath -like "$app\*" }
  $null = Wait-For 'the app and all it started ended' 30 { $opened.HasExited -and -not (Get-CimInstance Win32_Process | Where-Object $started) -and -not (Get-WebView2 $data) }
  if ($opened.ExitCode -ne 0) { throw "the app exited with $($opened.ExitCode) after its window closed" }
}

# Offers a new invite, as its link does, and gives it once the app shows whose session it is
function Send-Offer {
  $invite = (Invoke-Relay 'invite').invite
  $null = Send-Command $pc 'offer_session' @{ invite = $invite }
  $offer = Wait-For 'the app shows the offer' 15 { (Get-PcState 1).session.offer | Where-Object { $_.place -or $_.error } }
  if ($offer.place -cne $shown.place -or $offer.by -cne $shown.by) { throw "the app shows '$($offer.place)' by '$($offer.by)' $($offer.error.key)" }
  $invite
}

function Join-Session {
  $null = Send-Command $pc 'accept_session' @{ invite = (Send-Offer); voice = $false }
  $null = Wait-For 'the session is on, at its place' 30 { (Get-PcState 1).session.current | Where-Object { $_.status -eq 'on' -and $_.place -ceq $shown.place } }
  if (@(Get-SessionChild).Count -ne 1) { throw "$(@(Get-SessionChild).Count) session children run, not 1" }
}

function Wait-End([string]$Reason) {
  $null = Wait-For "the relay hears $Reason and no session child stays" 15 {
    $last = @((Invoke-Relay 'seen').messages)[-1]
    $last.type -eq 'end' -and $last.reason -eq $Reason -and -not (Get-SessionChild)
  }
}

function Test-Session {
  Open-App
  Start-Sleep 60
  $asked = (Invoke-Relay 'seen').paths
  if ($asked -or (Get-SessionChild)) { throw "with no link opened, the app asked the relay for '$asked' (nothing expected) and $(@(Get-SessionChild).Count) session children run (0 expected)" }
  'with no link opened, the app asked the relay nothing in 60 s'

  Join-Session
  $linked = Wait-For 'the relay has the state' 15 { Invoke-Relay 'seen' | Where-Object { @($_.messages).Count -ge 3 } }
  $hello, $caps, $state = $linked.messages[0..2]
  if ("$($linked.paths)" -cne '/session/v1/invite /session/v1/link') { throw "one session asked the relay for '$($linked.paths)'" }
  "the app showed '$($shown.place)' by '$($shown.by)', and the session is on with one look-up and one link"
  $can = Wait-For 'the app tells the commands of remote' 15 { (Get-Caps $pc @('-H', "X-Ritmelli-Remote: $token")).commands }
  $volume = $state.state.mix.volume
  if ("$($linked.messages[0..2].type)" -ne 'hello caps state' -or $hello.app -ne $info.version -or $caps.role -ne 'remote' -or
    "$($caps.commands)" -ne "$can" -or $volume -in $null, 0.37) {
    throw "the relay got $($linked.messages[0..2].type): version '$($hello.app)', role '$($caps.role)', commands '$($caps.commands)' of '$can', volume '$volume'"
  }
  "the relay got the version $($hello.app), the $(@($can).Count) commands of remote and the state, with the volume $volume"

  $null = Invoke-Relay 'say' @{ type = 'command'; id = 'volume-1'; name = 'volume'; args = @{ level = 0.37 } }
  $reply, $state = Wait-For 'a reply and a state no older' 15 {
    $new = (Invoke-Relay 'seen').messages | Select-Object -Skip @($linked.messages).Count
    $reply = $new | Where-Object type -eq 'reply'
    $state = $new | Where-Object { $_.type -eq 'state' -and $reply -and $_.rev -ge $reply.rev } | Select-Object -Last 1
    if ($state) { $reply, $state }
  }
  $now = Wait-For 'the app tells its volume' 15 { (Get-PcState 1).mix.volume }
  if (-not $reply.ok -or $reply.id -ne 'volume-1' -or $state.state.mix.volume -ne 0.37 -or $now -ne 0.37) {
    throw "the volume is '$now' in the app and '$($state.state.mix.volume)' at the relay, after the reply $($reply | ConvertTo-Json -Compress)"
  }
  'the relay set the volume to 0.37, in the app and in its next state'

  $before = @((Invoke-Relay 'down').messages).Count
  $null = Wait-For 'the session is lost, at its place' 15 { (Get-PcState 1).session.current | Where-Object { $_.status -eq 'lost' -and $_.place -ceq $shown.place } }
  Start-Sleep 5
  $null = Invoke-Relay 'up'
  $null = Wait-For 'the session is on again, at its place' 30 { (Get-PcState 1).session.current | Where-Object { $_.status -eq 'on' -and $_.place -ceq $shown.place } }
  $back = Wait-For 'the relay has the state again' 15 { $new = @((Invoke-Relay 'seen').messages | Select-Object -Skip $before); if ($new.Count -ge 3) { $new[0..2] } }
  if ("$($back.type)" -cne 'hello caps state' -or $back[0].resume -cne $linked.resume -or $back[2].state.mix.volume -ne 0.37) { throw "the session came back with '$($back.type)', the volume '$($back[2].state.mix.volume)', or another resume than the one the relay gave" }
  'with the link cut for 5 s, the session was lost, came back by its resume and told its state again'

  $null = Send-Command $pc 'end_session'
  $null = Wait-For 'the app shows no session' 15 { (Get-PcState 1).session | Where-Object { -not $_.current } }
  Wait-End 'host_ended'
  'end_session told the relay host_ended, and the session child ended'

  Join-Session
  Close-App
  Wait-End 'host_left'
  $paths = (Invoke-Relay 'seen').paths
  if ("$($paths -cne '/session/v1/link')" -cne '/session/v1/invite /session/v1/invite') { throw "two sessions with the microphone off asked the relay for '$paths' (two look-ups and links expected)" }
  'the window closed in a second session told the relay host_left, and no process stayed'

  Open-App
  $null = Send-Offer
  $null = Send-Command $pc 'decline_session'
  $null = Wait-For 'the app shows no offer and no session' 15 { (Get-PcState 1).session | Where-Object { -not $_.offer -and -not $_.current } }
  Start-Sleep 10
  $asked = (Invoke-Relay 'seen').paths | Select-Object -Skip $paths.Count
  if ("$asked" -cne '/session/v1/invite' -or (Get-SessionChild)) { throw "a declined offer asked the relay for '$asked' (one look-up expected) and $(@(Get-SessionChild).Count) session children run (0 expected)" }
  Close-App
  'a declined offer asked the relay for its place and nothing else, and started no session child'

  $logs = @(Get-ChildItem -LiteralPath "$data\logs" -Recurse -File)
  $empty = 'run.log', 'run.err', 'run.previous.log', 'run.previous.err' | Where-Object { $_ -notin ($logs | Where-Object Length).Name }
  if ($empty -or $secrets.Count -ne 9) { throw "logs with no text: '$empty' (none expected); texts to look for: $($secrets.Count) (9 expected: the place, 3 invites, 3 resumes, 2 tokens)" }
  foreach ($log in $logs) {
    $text = [IO.File]::ReadAllText($log.FullName)
    foreach ($secret in $secrets.Keys) { if ($text.Contains($secret)) { throw "$($log.Name) holds $($secrets[$secret])" } }
  }
  "none of the $($logs.Count) logs of the app holds the place, an invite, a resume or a token"
}

$files = "$work\cert.pem", "$work\key.pem"
& openssl.exe req -x509 -newkey rsa:2048 -nodes -subj "/CN=$name" -addext "subjectAltName=DNS:$name" -out $files[0] -keyout $files[1]
if ($LASTEXITCODE) { throw "openssl exited with $LASTEXITCODE" }
$certificate = [Security.Cryptography.X509Certificates.X509Certificate2]::new($files[0])
$roots = [Security.Cryptography.X509Certificates.X509Store]::new('Root', 'LocalMachine')
$roots.Open('ReadWrite')
Copy-Item -LiteralPath $hostsFile "$work\hosts"
Set-TestHook
try {
  Install $setup 0 "$work\setup.log"
  $argv = @("$PSScriptRoot\session_relay.py", 443) + $files | ForEach-Object { "`"$_`"" }
  $relay = Start-Process -FilePath "$root\.venv\Scripts\python.exe" -ArgumentList $argv -WindowStyle Hidden -RedirectStandardError "$work\relay.err" -PassThru
  try {
    $roots.Add($certificate)
    [IO.File]::AppendAllText($hostsFile, "`r`n127.0.0.1 $name`r`n")
    Clear-DnsClientCache
    $null = Wait-For "the relay answers at $name" 30 { try { Invoke-Relay 'seen' } catch { $null } }
    $env:LOCALAPPDATA = $work
    Test-Session
  } catch {
    foreach ($log in Get-ChildItem "$work\relay.err", "$data\logs\run*" -ErrorAction SilentlyContinue) { "--- $($log.Name)"; Get-Content -LiteralPath $log.FullName -Tail 40 }
    throw
  } finally {
    $env:LOCALAPPDATA = $LocalRoot
    $null = Invoke-Tool taskkill.exe '/F', '/T', '/PID', $relay.Id
    try { Copy-Item -LiteralPath "$work\hosts" $hostsFile } finally { $roots.Remove($certificate) }
    Clear-DnsClientCache
  }
} finally {
  try { if (Test-Path -LiteralPath "$app\unins000.exe") { $null = Invoke-Uninstall $app "$work\uninstall.log" } } finally { Remove-TestHook }
  $left = @(
    if ((Get-FileHash $hostsFile).Hash -ne (Get-FileHash "$work\hosts").Hash) { 'hosts' }
    if (Test-Path "Cert:\LocalMachine\Root\$($certificate.Thumbprint)") { 'the certificate' }
    foreach ($path in $app, $RitmelliKey) { if (Test-Path -LiteralPath $path) { $path } }
  )
  "changed and not put back: $(if ($left) { $left -join ', ' } else { 'nothing' })"
}
if ($left) { throw "not put back: $($left -join ', ')" }
exit 0 # curl on the event stream (28) and taskkill leave a non-zero $LASTEXITCODE
