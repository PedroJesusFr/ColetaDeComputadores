function Converter-Hexadecimal([byte[]]$Bytes) {
    return [BitConverter]::ToString($Bytes).Replace('-', '').ToLowerInvariant()
}

function Calcular-Hmac([byte[]]$Chave, [string]$Mensagem) {
    $hmac = New-Object Security.Cryptography.HMACSHA256
    try {
        $hmac.Key = $Chave
        return Converter-Hexadecimal ($hmac.ComputeHash([Text.Encoding]::ASCII.GetBytes($Mensagem)))
    } finally { $hmac.Dispose() }
}

function Nova-RequisicaoAssinada {
    param(
        [Parameter(Mandatory = $true)][string]$PastaProjeto,
        [Parameter(Mandatory = $true)][string]$Computador,
        [Parameter(Mandatory = $true)][byte[]]$Conteudo,
        [ValidateSet('/api/inventarios','/api/agentes/consultar','/api/agentes/resultado','/api/agentes/aguardar','/api/agentes/atualizacao/pacote','/api/agentes/atualizacao/resultado')][string]$Caminho = '/api/inventarios',
        [string]$Timestamp = ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds().ToString([Globalization.CultureInfo]::InvariantCulture)),
        [string]$Nonce = ([Guid]::NewGuid().ToString('N'))
    )
    $credencial = Obter-HeadersAgente -PastaProjeto $PastaProjeto -Computador $Computador
    if (!$credencial.ContainsKey('X-Inventory-Agent-Id')) {
        throw 'Envio assinado exige credencial individual.'
    }
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $chave = $sha.ComputeHash([Text.Encoding]::ASCII.GetBytes($credencial['X-Inventory-Key']))
        $hashCorpo = Converter-Hexadecimal ($sha.ComputeHash($Conteudo))
    } finally { $sha.Dispose() }
    $agenteId = $credencial['X-Inventory-Agent-Id']
    $credencial.Clear()
    $mensagem = @('LANO-REQUEST-V1', 'POST', $Caminho, $agenteId, $Timestamp, $Nonce, $hashCorpo) -join "`n"
    $assinatura = Calcular-Hmac $chave $mensagem
    return [PSCustomObject]@{
        Headers = @{
            'X-Inventory-Agent-Id' = $agenteId
            'X-Inventory-Timestamp' = $Timestamp
            'X-Inventory-Nonce' = $Nonce
            'X-Inventory-Signature' = $assinatura
        }
        Chave = $chave
        Nonce = $Nonce
        Assinatura = $assinatura
    }
}

function Confirmar-RespostaAssinada {
    param($Requisicao, [int]$Status, [byte[]]$Conteudo, [string]$Assinatura)
    if ($Status -ne 201 -or $Assinatura -cnotmatch '\A[0-9a-f]{64}\z') {
        throw 'Resposta do servidor nao autenticada.'
    }
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $hashCorpo = Converter-Hexadecimal ($sha.ComputeHash($Conteudo)) }
    finally { $sha.Dispose() }
    $mensagem = @('LANO-RESPONSE-V1', $Requisicao.Assinatura, $Requisicao.Nonce, $Status.ToString([Globalization.CultureInfo]::InvariantCulture), $hashCorpo) -join "`n"
    $esperada = Calcular-Hmac $Requisicao.Chave $mensagem
    $diferenca = 0
    for ($i = 0; $i -lt 64; $i++) {
        $diferenca = $diferenca -bor ([int][char]$esperada[$i] -bxor [int][char]$Assinatura[$i])
    }
    if ($diferenca -ne 0) { throw 'Resposta do servidor nao autenticada.' }
}
