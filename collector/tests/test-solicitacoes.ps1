$ErrorActionPreference = 'Stop'
$collector = Split-Path $PSScriptRoot -Parent
foreach ($nome in @('autenticacao-agente.ps1','assinatura-agente.ps1','transporte-agente.ps1','solicitacoes-agente.ps1')) { . (Join-Path $collector $nome) }
$temp = Join-Path ([IO.Path]::GetTempPath()) ('lano-requests-' + [Guid]::NewGuid().ToString('N'))
$config = Join-Path $temp 'config'
$scripts = Join-Path $temp 'collector'
$marcador = Join-Path $temp 'executado.txt'
$total = 0
function Verificar($Condicao) { if (!$Condicao) { throw 'Verificacao de solicitacoes falhou.' } }
try {
    New-Item -ItemType Directory -Path $config,$scripts | Out-Null
    @{ computador = $env:COMPUTERNAME; agenteId = ('a' * 32); chave = ('B' * 43) } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $config 'agent-credentials.json') -Encoding UTF8
    @{ servidor = @{ url = 'http://127.0.0.1:8001/api/inventarios' }; agente = @{ timeoutSegundos = 1 } } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $config 'agent-settings.json') -Encoding UTF8
    $script:Pedido = [PSCustomObject]@{ id = ('a' * 32); acao = 'coletar_inventario' }
    function Invoke-WebRequest {
        param([switch]$UseBasicParsing,$Uri,$Method,$Headers,$ContentType,$Body,$MaximumRedirection,$TimeoutSec)
        $bytes = [Text.Encoding]::UTF8.GetBytes((@{ solicitacao = $script:Pedido } | ConvertTo-Json -Compress))
        return [PSCustomObject]@{ StatusCode = 201; RawContentStream = (New-Object IO.MemoryStream(,$bytes)); Headers = @{ 'X-Inventory-Response-Signature' = ('0' * 64) } }
    }
    $rejeitou = $false
    try { Consultar-SolicitacoesAgente -PastaProjeto $temp } catch { $rejeitou = $true }
    Verificar ($rejeitou -and !(Test-Path -LiteralPath $marcador))
    $total++
    # A partir daqui simula respostas ja autenticadas para testar a lista de acoes.
    function Enviar-ControleAgente {
        param($PastaProjeto,$Caminho,$Dados)
        if ($Caminho -eq '/api/agentes/resultado') { $script:FalhaRegistrada = $Dados.erro -eq 'falha_coleta'; return @{ registrado = $true } }
        return [PSCustomObject]@{ solicitacao = $script:Pedido }
    }
    $scriptSender = Join-Path $scripts 'enviar-inventario.ps1'
    @'
param([string]$SolicitacaoId, [switch]$TravaAdquirida)
[IO.File]::WriteAllText((Join-Path (Split-Path $PSScriptRoot -Parent) 'executado.txt'), $SolicitacaoId)
'@ | Set-Content -LiteralPath $scriptSender -Encoding UTF8
    foreach ($acao in @('powershell','Remove-Item')) {
        $script:Pedido = [PSCustomObject]@{ id = ('a' * 32); acao = $acao }
        $rejeitou = $false
        try { Consultar-SolicitacoesAgente -PastaProjeto $temp } catch { $rejeitou = $true }
        Verificar ($rejeitou -and !(Test-Path -LiteralPath $marcador))
        $total++
    }
    $script:Pedido = [PSCustomObject]@{ id = 'identificador-invalido'; acao = 'coletar_inventario' }
    $rejeitou = $false
    try { Consultar-SolicitacoesAgente -PastaProjeto $temp } catch { $rejeitou = $true }
    Verificar ($rejeitou -and !(Test-Path -LiteralPath $marcador))
    $total++
    $script:Pedido = [PSCustomObject]@{ id = ('a' * 32); acao = 'coletar_inventario' }
    Consultar-SolicitacoesAgente -PastaProjeto $temp
    Verificar ((Get-Content -LiteralPath $marcador -Raw) -eq ('a' * 32))
    $total++
    Set-Content -LiteralPath $scriptSender -Value "throw 'Falha simulada'" -Encoding UTF8
    $script:FalhaRegistrada = $false
    try { Consultar-SolicitacoesAgente -PastaProjeto $temp } catch { }
    Verificar $script:FalhaRegistrada
    $total++
    Write-Output "$total verificacoes de solicitacoes aprovadas; nenhuma coleta real ou chamada de rede."
} finally {
    foreach ($arquivo in @($marcador, (Join-Path $scripts 'enviar-inventario.ps1'), (Join-Path $config 'agent-credentials.json'), (Join-Path $config 'agent-settings.json'))) {
        if (Test-Path -LiteralPath $arquivo) { Remove-Item -LiteralPath $arquivo -Force }
    }
    foreach ($pasta in @($scripts,$config,$temp)) { if (Test-Path -LiteralPath $pasta) { Remove-Item -LiteralPath $pasta } }
}
