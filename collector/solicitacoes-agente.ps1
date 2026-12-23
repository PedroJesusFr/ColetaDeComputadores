function Enviar-ControleAgente {
    param([string]$PastaProjeto, [ValidateSet('/api/agentes/consultar','/api/agentes/resultado','/api/agentes/aguardar','/api/agentes/atualizacao/pacote','/api/agentes/atualizacao/resultado')][string]$Caminho, $Dados)
    $config = Get-Content -LiteralPath (Join-Path $PastaProjeto 'config\agent-settings.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    Validar-EnderecoInventario $config.servidor.url | Out-Null
    $base = ([Uri]$config.servidor.url).GetLeftPart([UriPartial]::Authority)
    $corpo = [Text.Encoding]::UTF8.GetBytes(($Dados | ConvertTo-Json -Compress))
    $pedido = Nova-RequisicaoAssinada -PastaProjeto $PastaProjeto -Computador $env:COMPUTERNAME -Conteudo $corpo -Caminho $Caminho
    $timeout = [int]$config.agente.timeoutSegundos
    if ($Caminho -in @('/api/agentes/aguardar','/api/agentes/atualizacao/pacote','/api/agentes/atualizacao/resultado')) { $timeout = [Math]::Max(30, $timeout) }
    $resposta = Invoke-WebRequest -UseBasicParsing -Uri ($base + $Caminho) -Method Post -Headers $pedido.Headers `
        -ContentType 'application/json; charset=utf-8' -Body $corpo -MaximumRedirection 0 -TimeoutSec $timeout
    $bytes = $resposta.RawContentStream.ToArray()
    Confirmar-RespostaAssinada -Requisicao $pedido -Status $resposta.StatusCode -Conteudo $bytes -Assinatura $resposta.Headers['X-Inventory-Response-Signature']
    return [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json
}

function Consultar-SolicitacoesAgente {
    param([string]$PastaProjeto, [switch]$TravaAdquirida)
    $dados = Enviar-ControleAgente -PastaProjeto $PastaProjeto -Caminho '/api/agentes/consultar' -Dados @{ versao = 2 }
    if ($null -eq $dados.solicitacao) { return }
    Executar-SolicitacaoAgente -PastaProjeto $PastaProjeto -Solicitacao $dados.solicitacao -TravaAdquirida:$TravaAdquirida
}

function Executar-SolicitacaoAgente {
    param([string]$PastaProjeto, $Solicitacao, [switch]$TravaAdquirida)
    if ($solicitacao.acao -cne 'coletar_inventario' -or $solicitacao.id -isnot [string] -or
        $solicitacao.id -cnotmatch '\A[0-9a-f]{32}\z') { throw 'Solicitacao recebida nao e permitida.' }
    try {
        & (Join-Path $PastaProjeto 'collector\enviar-inventario.ps1') -SolicitacaoId $solicitacao.id -TravaAdquirida:$TravaAdquirida
        if (!$?) { throw 'A coleta solicitada nao foi confirmada.' }
    } catch {
        try {
            Enviar-ControleAgente -PastaProjeto $PastaProjeto -Caminho '/api/agentes/resultado' `
                -Dados @{ solicitacaoId = $solicitacao.id; erro = 'falha_coleta' } | Out-Null
        } catch { }
        throw 'Falha ao executar a coleta solicitada; consulte os logs do agente.'
    }
}
