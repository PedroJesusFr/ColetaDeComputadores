function Obter-VersaoCodigoAgente {
    param([string]$Raiz)
    $marca = Join-Path $Raiz 'installation.json'
    if (!(Test-Path -LiteralPath $marca)) { return 0 }
    $dados = Get-Content -LiteralPath $marca -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($dados.versao -ne 4 -or $dados.versaoCodigo -lt 4) { return 0 }
    return [int]$dados.versaoCodigo
}

function Registrar-SaudeAtualizacao {
    param([string]$Raiz, [int]$Versao)
    $arquivo = Join-Path $Raiz 'data\atualizacoes\pendente.json'
    if (!(Test-Path -LiteralPath $arquivo)) { return }
    $pedido = Get-Content -LiteralPath $arquivo -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($pedido.estado -eq 'testando' -and $pedido.versao -eq $Versao -and $pedido.id -cmatch '\A[0-9a-f]{32}\z') {
        $destino = Join-Path $Raiz ('data\atualizacoes\' + $pedido.id + '\saude.json')
        Gravar-EstadoAtualizacao $destino @{ id = $pedido.id; versao = $Versao }
    } elseif (!$pedido.confirmado -and $pedido.estado -in @('preparado','concluido','falhou')) {
        Start-ScheduledTask -TaskName 'Lanobrasil Inventory - Atualizacao'
    }
}

function Receber-AtualizacaoAgente {
    param([string]$Raiz, $Pedido, [int]$Versao)
    if ($Pedido.acao -cne 'atualizar_agente' -or $Pedido.id -cnotmatch '\A[0-9a-f]{32}\z' -or
        $Pedido.sha256 -cnotmatch '\A[0-9a-f]{64}\z' -or $Pedido.versao -isnot [int] -or
        $Pedido.versao -le $Versao -or $Pedido.tamanho -le 0 -or $Pedido.tamanho -gt 2097152) { throw 'Pedido de atualizacao invalido.' }
    $pasta = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $Raiz 'data\atualizacoes')
    New-Item -ItemType Directory -Path $pasta -Force | Out-Null
    $arquivo = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $pasta 'pendente.json')
    if (Test-Path -LiteralPath $arquivo) {
        $anterior = Get-Content -LiteralPath $arquivo -Raw -Encoding UTF8 | ConvertFrom-Json
        if (!$anterior.confirmado) { throw 'Ha uma atualizacao local aguardando recuperacao ou confirmacao.' }
    }
    $dados = Enviar-ControleAgente -PastaProjeto $Raiz -Caminho '/api/agentes/atualizacao/pacote' -Dados @{ id = $Pedido.id }
    if ($dados.versao -ne $Pedido.versao -or $dados.sha256 -cne $Pedido.sha256 -or $dados.conteudo.Length -gt 2796204) { throw 'Pacote nao corresponde ao pedido.' }
    $bytes = [Convert]::FromBase64String($dados.conteudo)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $hash = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
    if ($bytes.Length -ne $Pedido.tamanho -or $hash -cne $Pedido.sha256) { throw 'Pacote alterado.' }
    $job = Confirmar-CaminhoAtualizacao $Raiz (Join-Path $pasta $Pedido.id)
    New-Item -ItemType Directory -Path $job -ErrorAction Stop | Out-Null
    [IO.File]::WriteAllBytes((Join-Path $job 'pacote.zip'), $bytes)
    Gravar-EstadoAtualizacao $arquivo @{ id = $Pedido.id; versao = $Pedido.versao; sha256 = $Pedido.sha256;
        estado = 'preparado'; confirmado = $false; criadoEm = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() }
    Start-ScheduledTask -TaskName 'Lanobrasil Inventory - Atualizacao'
}
