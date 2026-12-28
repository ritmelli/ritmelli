# Item 8: the whole update from 0.900.1 to 0.900.2, and then the installed app opens.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$Work)
. "$PSScriptRoot\two_versions.ps1"
$log = "$app\atualizacao\instalador-0.900.2.log"
$result = "$app\microfone\result.json"
try {
  Install-First
  $first = Get-Content -LiteralPath $result -Raw | ConvertFrom-Json

  Say '== the server off'
  $code = Invoke-Round 300
  $s = Get-RunState
  Check "off: the task exited with $code, estado is $($s.estado), with an erro: $($s.erro)" ($code -eq 0 -and $s.estado -ceq 'parado' -and [bool]$s.erro)
  Check "off: ritmelli.exe is $(Get-Product)" ((Get-Product) -eq '0.900.1')

  Say '== the server on'
  $at = 'on'
  Resume-Server
  $began = Get-Date
  $code = Invoke-Round 600
  # it throws unless the log has Installation process succeeded and mic filter: ok, and ritmelli.exe is 0.900.2
  $null = Wait-Setup '0.900.2'
  $s = Get-RunState
  $ended = Wait-Until 20 { Get-SetupExit $s.pid $began }
  Get-Content -LiteralPath $log -Encoding UTF8 | Where-Object { $_ -match 'protected folder: |voices: |mic filter|Installation process' } | ForEach-Object { Write-Host "  instalador-0.900.2.log: $_" }
  Check "on: the task exited with $code, and the setup, pid $($s.pid), of the user $($ended.User), with $($ended.Code)" ($code -eq 0 -and $ended -and $ended.Code -eq 0)
  foreach ($line in 'Installation process succeeded', '   mic filter: ok$') { Check "on: instalador-0.900.2.log has '$line'" ([bool](Select-String -LiteralPath $log -Pattern $line -Quiet)) }
  Check "on: the log of estado.json is exactly $($s.log)" ($s.log -is [string] -and $s.log -ceq 'instalador-0.900.2.log')
  Check "on: ritmelli.exe is $(Get-Product), of the commit $(Get-Content "$app\_internal\commit.txt")" ((Get-Product) -eq '0.900.2')
  $text = Get-Content -LiteralPath $result -Raw
  Write-Host "  result.json, next to ritmelli.exe in microfone: $text"
  $r = $text | ConvertFrom-Json
  Check "on: result.json is of another mic setup than the first, with version $($r.version), ended $($r.ended), ok $($r.ok)" ($r.at -ne $first.at -and $r.version -ceq '0.900.2' -and $r.ended -is [bool] -and $r.ended -and $r.ok -is [bool] -and $r.ok)

  Say '== one more round'
  # it throws unless the round exits with 0, erro is gone, the types are those of idle.json and the log says previous install: done
  $lines = @(Test-Settled '0.900.2')
  $lines | ForEach-Object { Write-Host "  update log: $_" }
  Check 'settled: the update log says previous install: done (0.900.2)' ([bool]($lines | Where-Object { $_.Contains('previous install: done (0.900.2)') }))
  $s = Get-RunState
  Write-Host "  estado.json: $($s | ConvertTo-Json -Compress -Depth 12)"
  $names = @($s.PSObject.Properties.Name)
  $gold = Get-Content -LiteralPath "$root\src\ritmelli\update\fixtures\state\idle.json" -Raw | ConvertFrom-Json
  $type = { param($v) if ($null -eq $v) { 'null' } else { $v.GetType().Name } }
  $wrong = @($gold.PSObject.Properties | Where-Object { $_.Name -notin $names -or (& $type $s.($_.Name)) -ne (& $type $_.Value) } | ForEach-Object Name)
  $more = @($names | Where-Object { $_ -notin $gold.PSObject.Properties.Name })
  Check "settled: erro is gone: '$($s.erro)'; of the $(@($gold.PSObject.Properties).Count) keys of idle.json, with another type or missing: $($wrong.Count); more keys than those: $($more -join ', ')" (-not $s.erro -and -not $wrong)

  Set-Draft 'eight'
  $null = Invoke-Opening 'opened after the update'
  $told = @(Read-Told | Where-Object { ($_.kind -eq 'reason' -and $_.code -match '^(mic_)?setup\.') -or ($_.kind -eq 'fault' -and ($_.process -in 'mic_setup', 'mic_check', 'updater' -or $_.where -like 'aftermath.*')) })
  Show $told
  Check "opened: the readers told nothing: $($told.Count)" ($told.Count -eq 0)
  $kept = @{}
  Get-Content -LiteralPath $marks -Encoding UTF8 | Where-Object { $_ } | ForEach-Object { foreach ($p in ($_ | ConvertFrom-Json).PSObject.Properties) { $kept[$p.Name] = $p.Value } }
  Check 'opened: the bookmark of mic_setup is the SHA-256 of result.json, so it was read' ($kept['mic_setup'] -eq (Get-FileHash -LiteralPath $result).Hash)
  $bytes = [IO.File]::ReadAllBytes($log)
  $begin = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($bytes, 0, [Array]::IndexOf($bytes, [byte]10) + 1)) -replace '-'
  $mark = @($kept['setup_log'])
  Check "opened: the bookmark of setup_log is the SHA-256 of the first line of instalador-0.900.2.log and its end, $($mark[1][1]) of $($bytes.Length) bytes, so it was read" ($mark[0] -eq $begin -and $mark[1][1] -eq $bytes.Length)
} catch { Show-Failure $_ } finally {
  try { Stop-Server } catch { Say "the server: $_" }
  Remove-TestHook
}
Complete-Proof 'ITEM 8'
