# Um unico processo aguarda pedidos assinados; nao coleta durante a espera.
param()
$ErrorActionPreference = 'Stop'
$raiz = Split-Path $PSScriptRoot -Parent
$dados = Join-Path $raiz 'data'
New-Item -ItemType Directory -Path $dados -Force | Out-Null
$unico = $null
try {
    try { $unico = [IO.File]::Open((Join-Path $dados 'escuta.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
    catch [IO.IOException] {
        if (($_.Exception.HResult -band 65535) -in @(32,33)) { exit 0 }
        throw
    }
    foreach ($nome in @('autenticacao-agente.ps1','transporte-agente.ps1','assinatura-agente.ps1','solicitacoes-agente.ps1')) { . (Join-Path $PSScriptRoot $nome) }
    $versaoCodigo = 0
    $arquivoMarca = Join-Path $raiz 'installation.json'
    if (Test-Path -LiteralPath $arquivoMarca) {
        $marca = Get-Content -LiteralPath $arquivoMarca -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($marca.versao -eq 4) {
            . (Join-Path $PSScriptRoot 'atualizacao-agente.ps1')
            . (Join-Path $raiz 'bootstrap\bootstrap-atualizacao.ps1')
            $versaoCodigo = Obter-VersaoCodigoAgente $raiz
            if ($versaoCodigo -lt 4) { throw 'Versao de codigo invalida.' }
        }
    }
    $logs = Join-Path $raiz 'logs\agentes'
    New-Item -ItemType Directory -Path $logs -Force | Out-Null
    $log = Join-Path $logs ($env:COMPUTERNAME + '.log')
    $atraso = 5
    $falhaAnterior = $false
    while ($true) {
        try {
            $consulta = if ($versaoCodigo -ge 4) { @{ versao = 4; versaoCodigo = $versaoCodigo } } else { @{ versao = 3 } }
            $resposta = Enviar-ControleAgente -PastaProjeto $raiz -Caminho '/api/agentes/aguardar' -Dados $consulta
            if ($versaoCodigo -ge 4) {
                Registrar-SaudeAtualizacao $raiz $versaoCodigo
                if ($null -ne $resposta.atualizacao) {
                    try { Receber-AtualizacaoAgente $raiz $resposta.atualizacao $versaoCodigo }
                    catch {
                        Enviar-ControleAgente -PastaProjeto $raiz -Caminho '/api/agentes/atualizacao/resultado' -Dados @{
                            id = $resposta.atualizacao.id; estado = 'falhou'; versaoCodigo = $versaoCodigo
                        } | Out-Null
                        throw
                    }
                    break  # O bootstrap independente reinicia a escuta apos aplicar.
                }
            }
            if ($falhaAnterior) { Add-Content -LiteralPath $log -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] [INFO] Conexao de pedidos restabelecida.') }
            $falhaAnterior = $false
            $atraso = 5
            if ($null -eq $resposta.solicitacao) { continue }
            # Nao segura a trava de coleta enquanto aguarda no servidor.
            $trava = $null
            $prazo = [DateTime]::UtcNow.AddMinutes(2)
            try {
                while ($null -eq $trava) {
                    try { $trava = [IO.File]::Open((Join-Path $dados 'agente.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
                    catch [IO.IOException] {
                        if (($_.Exception.HResult -band 65535) -notin @(32,33) -or [DateTime]::UtcNow -ge $prazo) { throw }
                        Start-Sleep -Milliseconds 500
                    }
                }
                Executar-SolicitacaoAgente -PastaProjeto $raiz -Solicitacao $resposta.solicitacao -TravaAdquirida
            } finally { if ($null -ne $trava) { $trava.Dispose() } }
        } catch {
            if (!$falhaAnterior) { Add-Content -LiteralPath $log -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] [ERRO] Conexao de pedidos indisponivel ou coleta falhou; nova tentativa automatica.') }
            $falhaAnterior = $true
            Start-Sleep -Seconds $atraso
            $atraso = [Math]::Min(60, $atraso * 2)
        }
    }
} finally { if ($null -ne $unico) { $unico.Dispose() } }
