param([ValidateSet('Coletar', 'Reenviar', 'Consultar')][string]$Modo = 'Coletar')
$ErrorActionPreference = 'Stop'
$raiz = Split-Path $PSScriptRoot -Parent
$dados = Join-Path $raiz 'data'
if (!(Test-Path -LiteralPath $dados)) { New-Item -ItemType Directory -Path $dados -Force | Out-Null }
$trava = $null
try {
    try { $trava = [IO.File]::Open((Join-Path $dados 'agente.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
    catch [IO.IOException] {
        if (($_.Exception.HResult -band 65535) -in @(32,33)) { exit 0 }
        throw
    }
    if ($Modo -eq 'Consultar') {
        foreach ($nome in @('autenticacao-agente.ps1','transporte-agente.ps1','assinatura-agente.ps1','solicitacoes-agente.ps1')) { . (Join-Path $PSScriptRoot $nome) }
        Consultar-SolicitacoesAgente -PastaProjeto $raiz -TravaAdquirida
    } elseif ($Modo -eq 'Reenviar') {
        $fila = Join-Path $dados 'pendentes'
        if (!(Test-Path -LiteralPath $fila) -or !(Get-ChildItem -LiteralPath $fila -Filter '*.json' -File | Select-Object -First 1)) { exit 0 }
        & (Join-Path $PSScriptRoot 'enviar-inventario.ps1') -ReenviarPendentes -TravaAdquirida
        if (!$?) { exit 1 }
    } else {
        & (Join-Path $PSScriptRoot 'enviar-inventario.ps1') -TravaAdquirida
        if (!$?) { exit 1 }
    }
} catch {
    $logs = Join-Path $raiz 'logs\agentes'
    if (!(Test-Path -LiteralPath $logs)) { New-Item -ItemType Directory -Path $logs -Force | Out-Null }
    Add-Content -LiteralPath (Join-Path $logs ($env:COMPUTERNAME + '.log')) -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] [ERRO] Falha na comunicacao ou na solicitacao de coleta.')
    exit 1
} finally {
    if ($null -ne $trava) { $trava.Dispose() }
}
