# Carrega somente a credencial deste computador. Nunca faz fallback de uma
# credencial individual invalida para a chave compartilhada.
function Obter-HeadersAgente {
    param(
        [Parameter(Mandatory = $true)][string]$PastaProjeto,
        [Parameter(Mandatory = $true)][string]$Computador
    )

    $individual = Join-Path $PastaProjeto "config\agent-credentials.json"
    if (Test-Path -LiteralPath $individual) {
        try {
            $credencial = Get-Content -LiteralPath $individual -Raw -Encoding UTF8 | ConvertFrom-Json
        }
        catch {
            throw "Arquivo de credencial individual invalido."
        }
        if (
            $credencial.computador -isnot [string] -or
            $credencial.computador.Trim() -ine $Computador.Trim() -or
            $credencial.agenteId -isnot [string] -or
            $credencial.agenteId -cnotmatch '\A[0-9a-f]{32}\z' -or
            $credencial.chave -isnot [string] -or
            $credencial.chave -cnotmatch '\A[A-Za-z0-9_-]{43}\z'
        ) {
            throw "Credencial individual invalida ou pertencente a outro computador."
        }
        return @{
            "X-Inventory-Agent-Id" = $credencial.agenteId
            "X-Inventory-Key" = $credencial.chave
        }
    }

    $legado = Join-Path $PastaProjeto "config\agent-key.txt"
    if (!(Test-Path -LiteralPath $legado)) {
        throw "Arquivo de autenticacao nao encontrado."
    }
    $chave = (Get-Content -LiteralPath $legado -Raw -Encoding UTF8).Trim()
    if ([string]::IsNullOrWhiteSpace($chave)) {
        throw "Chave de autenticacao vazia."
    }
    return @{ "X-Inventory-Key" = $chave }
}
