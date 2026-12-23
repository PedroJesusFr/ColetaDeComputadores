function Obter-DestinoAgente {
    return Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'LanobrasilInventory'
}

function Exigir-Administrador {
    $usuario = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (!(New-Object Security.Principal.WindowsPrincipal($usuario)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Execute este script em PowerShell como administrador.'
    }
}

function Novo-AclAgente {
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in @('S-1-5-18', 'S-1-5-32-544')) {
        $regra = New-Object Security.AccessControl.FileSystemAccessRule((New-Object Security.Principal.SecurityIdentifier($sid)), 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.AddAccessRule($regra)
    }
    return $acl
}

function Validar-PacoteAgente {
    param([string]$Raiz, [string]$Computador = $env:COMPUTERNAME)
    . (Join-Path $Raiz 'collector\autenticacao-agente.ps1')
    . (Join-Path $Raiz 'collector\transporte-agente.ps1')
    $credencial = Obter-HeadersAgente -PastaProjeto $Raiz -Computador $Computador
    if (!$credencial.ContainsKey('X-Inventory-Agent-Id')) { throw 'Pacote exige credencial individual.' }
    $config = Get-Content -LiteralPath (Join-Path $Raiz 'config\agent-settings.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    Validar-EnderecoInventario $config.servidor.url | Out-Null
    if ([int]$config.agente.timeoutSegundos -lt 1 -or [int]$config.agente.timeoutSegundos -gt 120) { throw 'Timeout invalido.' }
    return $credencial['X-Inventory-Agent-Id']
}

function Novas-TarefasAgente {
    param([string]$Destino)
    $script = Join-Path $Destino 'collector\executar-agente.ps1'
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
    $semanal = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Friday -At '11:00'
    $periodico = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 30)
    $boot = New-ScheduledTaskTrigger -AtStartup
    $boot.Delay = 'PT2M'
    foreach ($definicao in @(
        @{ Nome = 'Lanobrasil Inventory - Coleta'; Modo = 'Coletar'; Gatilhos = @($semanal) },
        @{ Nome = 'Lanobrasil Inventory - Reenvio'; Modo = 'Reenviar'; Gatilhos = @($periodico, $boot) }
    )) {
        $acao = New-ScheduledTaskAction -Execute $powershell -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $script + '" -Modo ' + $definicao.Modo)
        [PSCustomObject]@{ Nome = $definicao.Nome; Tarefa = (New-ScheduledTask -Action $acao -Trigger $definicao.Gatilhos -Principal $principal -Settings $settings) }
    }
    $inicio = New-ScheduledTaskTrigger -AtStartup
    $inicio.Delay = 'PT30S'
    $continuo = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
    $acao = New-ScheduledTaskAction -Execute $powershell -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + (Join-Path $Destino 'collector\escutar-agente.ps1') + '"')
    [PSCustomObject]@{ Nome = 'Lanobrasil Inventory - Solicitacoes'; Tarefa = (New-ScheduledTask -Action $acao -Trigger $inicio -Principal $principal -Settings $continuo) }
    $recuperacao = New-ScheduledTaskTrigger -AtStartup
    $recuperacao.Delay = 'PT15S'
    $configAtualizador = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 20) `
        -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
    $acaoAtualizador = New-ScheduledTaskAction -Execute $powershell -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + (Join-Path $Destino 'bootstrap\bootstrap-atualizacao.ps1') + '"')
    [PSCustomObject]@{ Nome = 'Lanobrasil Inventory - Atualizacao'; Tarefa = (New-ScheduledTask -Action $acaoAtualizador -Trigger $recuperacao -Principal $principal -Settings $configAtualizador) }
}
