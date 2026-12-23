
# Lanobrasil Inventory
# Envio automatico - Versao 0.3
# Configuracao externa, autenticacao e logs

param([switch]$ReenviarPendentes, [ValidatePattern('\A[0-9a-f]{32}\z')][string]$SolicitacaoId, [switch]$TravaAdquirida)

$ErrorActionPreference = "Stop"

# ==========================================
# CAMINHOS
# ==========================================

$pastaProjeto = Split-Path $PSScriptRoot -Parent

# Tambem protege chamadas legadas que nao passam pelo wrapper de tarefas.
$travaLocal = $null
if (!$TravaAdquirida) {
    $pastaDados = Join-Path $pastaProjeto 'data'
    if (!(Test-Path -LiteralPath $pastaDados)) { New-Item -ItemType Directory -Path $pastaDados -Force | Out-Null }
    try { $travaLocal = [IO.File]::Open((Join-Path $pastaDados 'agente.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
    catch [IO.IOException] {
        if (($_.Exception.HResult -band 65535) -in @(32,33)) { Write-Output 'Outra coleta ou consulta ja esta em execucao.'; exit 0 }
        throw
    }
}

$coletor = Join-Path $PSScriptRoot "coletar-inventario.ps1"

$arquivo = Join-Path $pastaProjeto "data\$env:COMPUTERNAME.json"

. (Join-Path $PSScriptRoot "autenticacao-agente.ps1")
. (Join-Path $PSScriptRoot "transporte-agente.ps1")
. (Join-Path $PSScriptRoot "assinatura-agente.ps1")
. (Join-Path $PSScriptRoot "fila-agente.ps1")

$arquivoConfig = Join-Path $pastaProjeto "config\agent-settings.json"

# ==========================================
# LOGS
# ==========================================

$pastaLogs = Join-Path $pastaProjeto "logs\agentes"

if (!(Test-Path $pastaLogs)) {
    New-Item -ItemType Directory -Path $pastaLogs -Force | Out-Null
}

$arquivoLog = Join-Path $pastaLogs "$env:COMPUTERNAME.log"

function Registrar-Log {
    param(
        [string]$Mensagem,
        [string]$Nivel = "INFO"
    )

    $data = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

    Add-Content -Path $arquivoLog -Value "[$data] [$Nivel] $Mensagem"
}

# ==========================================
# EXECUCAO
# ==========================================

try {
    Registrar-Log "Iniciando agente Lanobrasil Inventory"

    Write-Host "Iniciando Lanobrasil Inventory..." -ForegroundColor Cyan

    # ======================================
    # CARREGAR CONFIGURACAO
    # ======================================

    if (!(Test-Path $arquivoConfig)) {
        throw "Arquivo de configuracao nao encontrado."
    }

    $config = Get-Content $arquivoConfig -Raw | ConvertFrom-Json

    $urlApi = [string]$config.servidor.url
    $timeout = [int]$config.agente.timeoutSegundos

    if ([string]::IsNullOrWhiteSpace($urlApi) -or $timeout -le 0) {
        throw "Configuracao do agente invalida."
    }

    Validar-EnderecoInventario -Endereco $urlApi | Out-Null

    Registrar-Log "Configuracao carregada"

    # ======================================
    # AUTENTICACAO
    # ======================================

    $credencialLocal = Obter-HeadersAgente -PastaProjeto $pastaProjeto -Computador $env:COMPUTERNAME
    if (!$credencialLocal.ContainsKey('X-Inventory-Agent-Id')) { throw 'Envio assinado exige credencial individual.' }
    $credencialLocal.Clear()

    # ======================================
    # COLETA
    # ======================================

    if (!$ReenviarPendentes) {
    Registrar-Log "Iniciando coleta de hardware"

    Write-Host "Coletando hardware..."

    if (!(Test-Path $coletor)) {
        throw "Script coletor nao encontrado."
    }

    $inicio = (Get-Date).ToUniversalTime()

    & $coletor

    if (!$?) {
        throw "O script de coleta retornou falha."
    }

    # ======================================
    # VALIDACAO DO INVENTARIO
    # ======================================

    if (!(Test-Path $arquivo)) {
        throw "Arquivo de inventario nao encontrado."
    }

    $dadosArquivo = Get-Item $arquivo

    if ($dadosArquivo.LastWriteTimeUtc -lt $inicio.AddSeconds(-2)) {
        throw "Inventario nao atualizado nesta execucao."
    }
    if ($dadosArquivo.Length -gt 262144 -or $dadosArquivo.Length -eq 0) { throw 'Tamanho do inventario invalido.' }

    Registrar-Log "Coleta concluida"

    if ($SolicitacaoId) {
        $inventarioSolicitado = Get-Content -LiteralPath $arquivo -Raw -Encoding UTF8 | ConvertFrom-Json
        $inventarioSolicitado | Add-Member -NotePropertyName solicitacaoId -NotePropertyValue $SolicitacaoId -Force
        $inventarioSolicitado | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $arquivo -Encoding UTF8
    }

    $fila = Join-Path $pastaProjeto 'data\pendentes'
    if (!(Test-Path -LiteralPath $fila)) { New-Item -ItemType Directory -Path $fila -Force | Out-Null }
    $nomePendente = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffffffZ') + '-' + [Guid]::NewGuid().ToString('N') + '.json'
    $arquivoPendente = Join-Path $fila $nomePendente
    [IO.File]::Copy($arquivo, $arquivoPendente, $false)
    }

    # ======================================
    # ENVIO
    # ======================================

    Registrar-Log "Iniciando envio do inventario"

    Write-Host "Enviando inventario autenticado..."

    $limite = if ($SolicitacaoId) { 100 } else { 10 }
    $enviados = Enviar-FilaInventarios -PastaProjeto $pastaProjeto -Computador $env:COMPUTERNAME -UrlApi $urlApi -Timeout $timeout -Limite $limite
    if ($SolicitacaoId -and (Test-Path -LiteralPath $arquivoPendente)) { throw 'Coleta solicitada ainda esta pendente de envio.' }

    # ======================================
    # SUCESSO
    # ======================================

    Registrar-Log "Inventario enviado com sucesso"

    Write-Host "Inventario enviado com sucesso!" -ForegroundColor Green

    Write-Host "Computador: $env:COMPUTERNAME. Coletas confirmadas: $enviados"
}
catch {
    $mensagemErro = $_.Exception.Message

    Registrar-Log "Falha na execucao: $mensagemErro" "ERRO"

    Write-Host "Falha no envio: $mensagemErro" -ForegroundColor Red

    exit 1
} finally {
    if ($null -ne $travaLocal) { $travaLocal.Dispose() }
}
