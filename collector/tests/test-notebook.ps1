$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'instalacao-comum.ps1')
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'fila-agente.ps1')
$total = 0
function Verificar($Valor) { if (!$Valor) { throw 'Verificacao do notebook falhou.' } }
$acl = Novo-AclAgente
Verificar ($acl.AreAccessRulesProtected -and $acl.Access.Count -eq 2)
foreach ($regra in $acl.Access) {
    Verificar ($regra.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -in @('S-1-5-18','S-1-5-32-544'))
}
$total += 3
$planos = @(Novas-TarefasAgente -Destino 'C:\ProgramData\LanobrasilInventory')
Verificar ($planos.Count -eq 4)
$total++
foreach ($plano in $planos) {
    $usuario = $plano.Tarefa.Principal.UserId
    $sid = if ($usuario -like 'S-1-*') { $usuario } else { (New-Object Security.Principal.NTAccount($usuario)).Translate([Security.Principal.SecurityIdentifier]).Value }
    Verificar ($sid -eq 'S-1-5-18')
    Verificar ($plano.Tarefa.Settings.StartWhenAvailable -and !$plano.Tarefa.Settings.DisallowStartIfOnBatteries -and !$plano.Tarefa.Settings.StopIfGoingOnBatteries)
    Verificar ($plano.Tarefa.Settings.MultipleInstances.ToString() -eq 'IgnoreNew')
    $total += 3
}
Verificar ($planos[0].Tarefa.Triggers[0].DaysOfWeek -eq 32)
Verificar ($planos[1].Tarefa.Triggers[0].Repetition.Interval -eq 'PT30M')
Verificar ($planos[2].Tarefa.Triggers[0].CimClass.CimClassName -eq 'MSFT_TaskBootTrigger')
$total += 3
Verificar ($planos[3].Tarefa.Actions[0].Arguments -like '*bootstrap\bootstrap-atualizacao.ps1*')
Verificar ($planos[3].Tarefa.Triggers[0].CimClass.CimClassName -eq 'MSFT_TaskBootTrigger')
$total += 2
Verificar ($planos[2].Tarefa.Settings.ExecutionTimeLimit -eq 'PT0S')
Verificar ($planos[2].Tarefa.Settings.RestartCount -eq 999)
Verificar ($planos[2].Tarefa.Actions[0].Arguments -like '*escutar-agente.ps1*')
$total += 3

# Simula rede fora do ar e confirmacao invalida: a fila deve permanecer.
function Nova-RequisicaoAssinada { param($PastaProjeto,$Computador,$Conteudo); return @{ Headers = @{} } }
function Invoke-WebRequest {
    param([switch]$UseBasicParsing,$Uri,$Method,$Headers,$ContentType,$Body,$MaximumRedirection,$TimeoutSec)
    if ($script:Offline) { throw 'Rede indisponivel simulada' }
    return [PSCustomObject]@{ StatusCode = 201; RawContentStream = (New-Object IO.MemoryStream(,[byte[]]@(123,125))); Headers = @{} }
}
function Confirmar-RespostaAssinada { param($Requisicao,$Status,$Conteudo,$Assinatura); if (!$script:Confirmada) { throw 'Confirmacao invalida simulada' } }
$temp = Join-Path ([IO.Path]::GetTempPath()) ('lano-notebook-' + [Guid]::NewGuid().ToString('N'))
$fila = Join-Path $temp 'data\pendentes'
$item = Join-Path $fila 'teste.json'
try {
    New-Item -ItemType Directory -Path $fila -Force | Out-Null
    Set-Content -LiteralPath $item -Value '{}' -Encoding UTF8
    foreach ($modo in @('Offline','Invalida')) {
        $script:Offline = $modo -eq 'Offline'
        $script:Confirmada = $false
        $falhou = $false
        try { Enviar-FilaInventarios -PastaProjeto $temp -Computador 'PC' -UrlApi 'http://192.168.0.109:8001/api/inventarios' -Timeout 1 | Out-Null } catch { $falhou = $true }
        Verificar ($falhou -and (Test-Path -LiteralPath $item))
        $total++
    }
    $script:Offline = $false
    $script:Confirmada = $true
    $enviados = Enviar-FilaInventarios -PastaProjeto $temp -Computador 'PC' -UrlApi 'http://192.168.0.109:8001/api/inventarios' -Timeout 1
    Verificar ($enviados -eq 1 -and !(Test-Path -LiteralPath $item))
    $total++
    Write-Output "$total verificacoes de notebook aprovadas; nenhuma tarefa registrada."
} finally {
    if (Test-Path -LiteralPath $item) { Remove-Item -LiteralPath $item }
    foreach ($pasta in @($fila, (Join-Path $temp 'data'), $temp)) { if (Test-Path -LiteralPath $pasta) { Remove-Item -LiteralPath $pasta } }
}
