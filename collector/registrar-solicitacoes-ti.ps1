# Integra o agente legado do TI sem trocar usuario nem horario da coleta semanal.
$ErrorActionPreference = 'Stop'
if ($env:COMPUTERNAME -ine 'TI') { throw 'Este script e exclusivo do servidor TI; use o instalador nos demais PCs.' }
$raiz = Split-Path $PSScriptRoot -Parent
$semanal = Get-ScheduledTask -TaskName 'Lanobrasil Inventory Agent.' -ErrorAction Stop
if ($semanal.State -eq 'Running') { throw 'Aguarde a coleta semanal em andamento terminar.' }
if ($semanal.Actions.Arguments -notlike ('*' + $raiz + '\collector\*')) { throw 'A tarefa semanal nao pertence a este projeto.' }
$nome = 'Lanobrasil Inventory - Solicitacoes TI'
$launcher = Join-Path $PSScriptRoot 'consultar-ti-oculto.vbs'
$existente = Get-ScheduledTask -TaskName $nome -ErrorAction SilentlyContinue
if ($existente -and $existente.Actions.Arguments -notlike ('*' + $raiz + '\collector\executar-agente.ps1*') -and $existente.Actions.Arguments -notlike ('*"' + $launcher + '"*')) { throw 'Nome de tarefa ocupado por outra instalacao.' }
$backup = Join-Path $raiz ('config\tarefa-semanal-before-manual-' + (Get-Date -Format 'yyyyMMdd-HHmmss-ffff') + '.xml')
Export-ScheduledTask -TaskName $semanal.TaskName | Set-Content -LiteralPath $backup -Encoding UTF8
$executavel = Join-Path $env:SystemRoot 'System32\wscript.exe'
if (!(Test-Path -LiteralPath $launcher) -or !(Test-Path -LiteralPath $executavel)) { throw 'Inicializador sem janela indisponivel.' }
$acao = New-ScheduledTaskAction -Execute $executavel -Argument ('//B //Nologo "' + $launcher + '"') -WorkingDirectory $raiz
$identidade = [Security.Principal.WindowsIdentity]::GetCurrent()
$administrador = (New-Object Security.Principal.WindowsPrincipal($identidade)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($administrador) {
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $gatilho = New-ScheduledTaskTrigger -AtStartup
    $gatilho.Delay = 'PT30S'
} else {
    $principal = New-ScheduledTaskPrincipal -UserId $identidade.User.Value -LogonType Interactive -RunLevel Limited
    $gatilho = New-ScheduledTaskTrigger -AtLogOn -User $identidade.User.Value
}
$config = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
if ($existente -and $existente.State -eq 'Running') { Stop-ScheduledTask -TaskName $nome }
Register-ScheduledTask -TaskName $nome -Action $acao -Trigger $gatilho -Settings $config -Principal $principal -Force | Out-Null
# A tarefa semanal fica intacta; o sender legado agora usa a mesma trava.
Start-ScheduledTask -TaskName $nome
if ($administrador) { Write-Output 'Escuta do TI registrada junto do Windows como SYSTEM, sem janela e sem login.' }
else { Write-Output 'Escuta do TI registrada ao entrar no Windows, sem janela. Execute este mesmo script como administrador para iniciar antes do login.' }
Write-Output 'Horario e usuario da coleta semanal preservados.'
