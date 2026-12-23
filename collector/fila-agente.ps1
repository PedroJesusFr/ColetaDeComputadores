function Enviar-FilaInventarios {
    param([string]$PastaProjeto, [string]$Computador, [string]$UrlApi, [int]$Timeout, [ValidateRange(1,100)][int]$Limite = 10)
    $fila = Join-Path $PastaProjeto 'data\pendentes'
    if (!(Test-Path -LiteralPath $fila)) { return 0 }
    $raiz = [IO.Path]::GetFullPath($fila).TrimEnd('\') + '\'
    $enviados = 0
    foreach ($item in @(Get-ChildItem -LiteralPath $fila -Filter '*.json' -File | Sort-Object Name | Select-Object -First $Limite)) {
        if (!$item.FullName.StartsWith($raiz, [StringComparison]::OrdinalIgnoreCase) -or
            ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Arquivo fora da fila permitida.' }
        $conteudo = [IO.File]::ReadAllBytes($item.FullName)
        if ($conteudo.Length -gt 262144) { throw 'Inventario ultrapassa o limite de envio.' }
        $pedido = Nova-RequisicaoAssinada -PastaProjeto $PastaProjeto -Computador $Computador -Conteudo $conteudo
        $resposta = Invoke-WebRequest -UseBasicParsing -Uri $UrlApi -Method Post -Headers $pedido.Headers `
            -ContentType 'application/json; charset=utf-8' -Body $conteudo -MaximumRedirection 0 -TimeoutSec $Timeout
        Confirmar-RespostaAssinada -Requisicao $pedido -Status $resposta.StatusCode `
            -Conteudo $resposta.RawContentStream.ToArray() -Assinatura $resposta.Headers['X-Inventory-Response-Signature']
        Remove-Item -LiteralPath $item.FullName -Force
        $enviados++
    }
    return $enviados
}
