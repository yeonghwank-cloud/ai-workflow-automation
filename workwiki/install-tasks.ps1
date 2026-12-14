# 작업위키 자동 실행 등록 (다시 실행해도 안전: 같은 이름은 덮어씀)
# 실행: powershell -ExecutionPolicy Bypass -File "<볼트>\_system\install-tasks.ps1"
$ErrorActionPreference = 'Stop'
$vault    = Split-Path $PSScriptRoot -Parent   # 이 스크립트는 <볼트>\_system 안에 둔다
$launcher = Join-Path $PSScriptRoot 'workwiki.py'
$pyw      = Join-Path $env:WINDIR 'pyw.exe'
$user     = "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited

# 1) 30분마다 수집 (LLM 미사용, 몇 초)
$a1 = New-ScheduledTaskAction -Execute $pyw -Argument "-3 `"$launcher`" collect" -WorkingDirectory $vault
$t1 = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration (New-TimeSpan -Days 3650)
$s1 = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 20) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName '작업위키-수집' -Action $a1 -Trigger $t1 -Settings $s1 -Principal $principal -Description '에이전트 대화 원본을 작업위키 raw/로 수집 (workwiki collect)' -Force | Out-Null

# 2) 매일 23:30 수집(Hermes 포함) → 헤드리스 Claude 정리 → 점검. 꺼져 있었으면 다음 로그온 때 실행
$a2 = New-ScheduledTaskAction -Execute $pyw -Argument "-3 `"$launcher`" nightly" -WorkingDirectory $vault
$t2 = New-ScheduledTaskTrigger -Daily -At '23:30'
$s2 = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName '작업위키-야간정리' -Action $a2 -Trigger $t2 -Settings $s2 -Principal $principal -Description '작업위키 야간 정리 (workwiki nightly: collect → compile → lint)' -Force | Out-Null

Get-ScheduledTask -TaskName '작업위키-*' | Select-Object TaskName, State, @{n='Next';e={(Get-ScheduledTaskInfo $_).NextRunTime}}
