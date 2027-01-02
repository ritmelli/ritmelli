# What the installed app of this Build tells of an update task that keeps failing. It wants a machine without Ritmelli.
# Each state comes from a real round of the installed ritmelli.exe --atualizador. Only its time, or the version on offer, is then edited.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\test_build.ps1"
$script:wrong = 0
$public = '0yJK5eHVUM/yady5ntkKdYV2hI7k+1K8+MPaGtP6uMM='
$same = '{"formato": 1, "app": "ritmelli", "versao": "0.900.0", "instalador": {"url": "http://127.0.0.1:8765/setup.exe", "sha256": "1e2b077c35047d12de3082250c96bb2585d4a8f3e311adf91be69050a532a070", "tamanho": 31}}', '{"chave": 1, "assinatura": "AH4OvKz7kUwSqHa1Q+rZmlkR10b3lf/po8es87wWDwS35dEGngyviAQ7S1icfuJiy0MBNRdQdd10fxkLtfZDBA=="}'
$damaged = '{"formato": 1, "app": "ritmelli", "versao": "0.900.5", "instalador": {"url": "http://127.0.0.1:8765/setup.exe", "sha256": "0000000000000000000000000000000000000000000000000000000000000000", "tamanho": 31}}', '{"chave": 1, "assinatura": "WFaF4pjblVdgolGaFxk4Q0D371Ux+HLh3Mqb2JNxbONxS5JQbd34MPTxhLFjxjYF/6FOaev5FYGsvhGw0cUSCg=="}'
$where = "$env:ProgramFiles\Ritmelli"
$exe, $folder = "$where\ritmelli.exe", "$where\atualizacao"
$file, $log = "$folder\estado.json", "$folder\atualizador.log"
$work = (New-Item -ItemType Directory (Join-Path $env:RUNNER_TEMP "failing-$PID")).FullName
$served = (New-Item -ItemType Directory "$work\served").FullName
$oldLocal, $oldCache = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
$script:server, $script:app = $null, $null

function Say([bool]$Ok, [string]$What) {
  if (-not $Ok) { $script:wrong++ }
  Write-Host ('{0:HH:mm:ss} {1} {2}' -f [DateTime]::UtcNow, $(if ($Ok) { 'ok   ' } else { 'WRONG' }), $What)
}

function Write-Text([string]$Path, [string]$Text) { [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding $false)) }
function Read-Left { [IO.File]::ReadAllText($file) }

# A new data folder: the app that opens on it has no journal and no bookmark.
function Use-Data([string]$Name) {
  $env:LOCALAPPDATA = (New-Item -ItemType Directory -Force "$work\$Name\local").FullName
  $env:XDG_CACHE_HOME = (New-Item -ItemType Directory -Force "$work\$Name\cache").FullName
  $script:logs = "$env:LOCALAPPDATA\Ritmelli\logs"
  $script:seen = 0
}

function Publish($Manifest) {
  Write-Text "$served\manifest.json" $Manifest[0]
  Write-Text "$served\manifest.json.sig" $Manifest[1]
  Write-Text "$served\setup.exe" "not a setup, and never started`n"
  if ($script:server) { return }
  $python = (Get-Command python).Source
  $script:server = Start-Process -FilePath $python -ArgumentList '-I', '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$served`"" -WindowStyle Hidden -PassThru
  if (-not (Wait-Until 30 { try { Invoke-WebRequest 'http://127.0.0.1:8765/manifest.json' -UseBasicParsing -TimeoutSec 2 } catch { $null } })) { throw 'the local server did not come up' }
}

function Unpublish {
  if ($script:server) { Stop-Process -Id $script:server.Id -Force; $script:server.WaitForExit(); $script:server = $null }
}

function Invoke-Round([string]$What, [int]$Expected, [string]$Place) {
  $p = Start-Process -FilePath $exe -ArgumentList '--atualizador' -WorkingDirectory $where -PassThru
  $null = $p.Handle
  if (-not $p.WaitForExit(120000)) { $p.Kill(); throw 'the round still runs after 2 min' }
  $left = Read-Left | ConvertFrom-Json
  $nova = if ($left.nova) { $left.nova.versao } else { 'none' }
  Say ($p.ExitCode -eq $Expected -and "$($left.fault.where)" -eq $Place) "round, ${What}: exit code $($p.ExitCode); estado $($left.estado), erro '$($left.erro)', fault '$($left.fault.where)' $($left.fault.fault.type), nova $nova, versao '$($left.versao)', instalada '$($left.instalada)', falhas $(ConvertTo-Json $left.falhas -Compress), quando $($left.quando)"
}

# What the journal has more than at the last call, of the update task and of the readers.
function Read-Told {
  $all = @(Get-Content -LiteralPath "$logs\diagnostics.jsonl" -Encoding UTF8 | ForEach-Object { ConvertFrom-Json $_ })
  $told = foreach ($each in $all | Select-Object -Skip $script:seen) {
    if ("$($each.code)" -like 'updater.*') { "$($each.code) days $($each.numbers.days) setups_failed $($each.numbers.setups_failed)" }
    if ($each.kind -eq 'fault' -and ($each.process -eq 'updater' -or "$($each.where)" -like 'aftermath.*')) { "fault $($each.process) $($each.where) $($each.fault.type)" }
  }
  $script:seen = $all.Count
  if ($told) { @($told) -join ', ' } else { 'nothing' }
}

# The reader keeps the digest of the state it read, and the app writes its bookmarks again in each opening.
function Test-Opening([string]$What, [string]$Expected) {
  $began = [DateTime]::UtcNow
  $script:app = Start-Process -FilePath $exe -WorkingDirectory $where -PassThru
  $null = $app.Handle
  $hash, $marks = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash, "$logs\aftermath.json"
  $kept = Wait-Until 180 {
    if ($app.HasExited) { throw "the app exited with $($app.ExitCode)" }
    try {
      if ((Get-Item -LiteralPath $marks -ErrorAction Stop).LastWriteTimeUtc -gt $began) {
        $line = Get-Content -LiteralPath $marks -ErrorAction Stop | Where-Object { $_ -like '{"updater_failing":*' }
        if (($line | ConvertFrom-Json).updater_failing[0] -eq $hash) { $line }
      }
    } catch { $null }
  }
  $after = [int]([DateTime]::UtcNow - $began).TotalSeconds
  Start-Sleep 15
  $closed = Wait-Until 90 { try { $null = Send-Command 'http://127.0.0.1:8799' 'shutdown' -Timeout 10 } catch { }; $app.WaitForExit(5000) }
  if (-not $closed) { throw 'the app did not close' }
  $told = Read-Told
  Say ($kept -and $app.ExitCode -eq 0 -and $told -eq $Expected) "app, ${What}: $told (wanted $Expected); read after $after s, closed with exit code $($app.ExitCode); bookmark $kept"
  Start-Sleep 3
}

$info, $setup = Get-Build (Resolve-Path $Build).Path
$before = Read-State $where
try {
  Set-TestHook
  $null = New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value 'http://127.0.0.1:8765/manifest.json' -Force
  $null = New-ItemProperty -LiteralPath $HookKey -Name Chave -Value $public -Force
  $null = New-ItemProperty -LiteralPath $HookKey -Name SoHttps -PropertyType DWord -Value 0 -Force
  Install $setup 0 "$work\setup.log"
  $null = Disable-ScheduledTask -TaskName 'Ritmelli Atualiza'
  $null = Wait-Until 60 { (Get-ScheduledTask -TaskName 'Ritmelli Atualiza').State -ne 'Running' }
  $sha = (Get-FileHash -LiteralPath $exe).Hash
  Say ($sha -eq $info.artifacts.'ritmelli.exe'.sha256) "installed $($info.version) of the commit $($info.commit), ritmelli.exe $sha"
  Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue

  Write-Host '--- item 1: a round that failed at the check 3 days ago'
  Use-Data 'one'
  Invoke-Round 'nothing listens at the address of the manifest' 0 'check'
  $then = [DateTime]::Now.AddDays(-3).ToString('s')
  Write-Text $file ((Read-Left) -replace '"quando": "[^"]*"', "`"quando`": `"$then`"")
  Test-Opening 'that round, now 3 days old' 'fault updater check URLError, updater.failing days 0 setups_failed 0'
  Test-Opening 'opened again on the same state' 'nothing'

  Write-Host '--- item 1: a check that failed now, and one failed setup of a newer version'
  Write-Text $file "{`"estado`": `"instalando`", `"progresso`": 1.0, `"nova`": {`"versao`": `"0.900.5`"}, `"pid`": 999999, `"versao`": `"0.900.5`", `"de`": `"0.900.0`", `"log`": `"instalador-0.900.5.log`", `"quando`": `"$then`"}"
  Invoke-Round 'the setup of 0.900.5 ended without it, and nothing listens' 0 'check'
  Test-Opening 'that round' 'fault updater check URLError, updater.failing days 3 setups_failed 1'
  Test-Opening 'opened again on the same state' 'nothing'

  Write-Host '--- item 1: a download that failed for the version of the app'
  Remove-Item -LiteralPath $file
  Publish $damaged
  Invoke-Round 'the setup of 0.900.5 does not match its manifest' 0 'download'
  $newer = Read-Left
  Write-Text $file ($newer -replace '"versao": "0\.900\.5"', '"versao": "0.900.0"')
  Test-Opening 'that state about 0.900.0, the version of the app' 'nothing'
  Use-Data 'two'
  Test-Opening 'the same one, in an app with no bookmark' 'nothing'
  Use-Data 'control'
  Write-Text $file $newer
  Test-Opening 'control: the state as the round left it, about 0.900.5' 'fault updater download Refused, updater.failing days 0 setups_failed 0'

  Write-Host '--- item 5: a folder in the place of the log of the task, after an update that went well'
  Use-Data 'five'
  Publish $same
  Write-Text $file "{`"estado`": `"instalando`", `"progresso`": 1.0, `"nova`": {`"versao`": `"0.900.0`"}, `"pid`": 999999, `"versao`": `"0.900.0`", `"de`": `"0.899.9`", `"log`": `"instalador-0.900.0.log`", `"quando`": `"$then`"}"
  Invoke-Round 'the update to 0.900.0 went well' 0 ''
  Test-Opening 'that round' 'nothing'
  Remove-Item -LiteralPath $log -Force
  $null = New-Item -ItemType Directory $log
  Invoke-Round 'with the folder there' 70 'round'
  Test-Opening 'that round' 'fault updater round PermissionError, updater.failing days 0 setups_failed 0'
  Test-Opening 'opened again on the same state' 'nothing'
  Remove-Item -LiteralPath $log -Force
} catch {
  Say $false "stopped: $_ $($_.ScriptStackTrace)"
} finally {
  if ($app -and -not $app.HasExited) { Stop-Process -Id $app.Id -Force -ErrorAction SilentlyContinue }
  Unpublish
  $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $oldLocal, $oldCache
  if (Test-Path -LiteralPath "$where\unins000.exe") { $null = Invoke-Uninstall $where "$work\uninstall.log" }
  Remove-TestHook
  $diff = @(Compare-State $before (Read-State $where) '')
  Say (-not $diff -and -not (Test-Path -LiteralPath $where)) "the machine is back as it was: $(if ($diff) { $diff -join '; ' } else { 'no difference' })"
}
Write-Host $(if ($wrong) { "$wrong WRONG" } else { 'all as expected' })
exit [int][bool]$wrong
