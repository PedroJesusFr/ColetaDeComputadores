# Testes locais sem Pester, sem coleta e sem chamadas de rede.
$ErrorActionPreference = "Stop"
. (Join-Path (Split-Path $PSScriptRoot -Parent) "autenticacao-agente.ps1")

$pastaTeste = Join-Path ([IO.Path]::GetTempPath()) ("lano-auth-test-" + [Guid]::NewGuid().ToString("N"))
$configTeste = Join-Path $pastaTeste "config"
$individual = Join-Path $configTeste "agent-credentials.json"
$legado = Join-Path $configTeste "agent-key.txt"
$testes = 0

function Verificar($Condicao) {
    if (!$Condicao) { throw "Verificacao de autenticacao falhou." }
}

function Deve-Falhar($Acao) {
    $falhou = $false
    try { & $Acao | Out-Null } catch { $falhou = $true }
    Verificar $falhou
}

try {
    New-Item -ItemType Directory -Path $configTeste | Out-Null
    Deve-Falhar { Obter-HeadersAgente -PastaProjeto $pastaTeste -Computador "TI" }
    $testes++

    Set-Content -LiteralPath $legado -Value "chave-ficticia-legada" -Encoding UTF8
    $headers = Obter-HeadersAgente -PastaProjeto $pastaTeste -Computador "TI"
    Verificar ($headers.Count -eq 1 -and $headers["X-Inventory-Key"] -eq "chave-ficticia-legada")
    $testes++

    $credencial = @{ computador = "ti"; agenteId = ("a" * 32); chave = ("B" * 43) }
    $credencial | ConvertTo-Json | Set-Content -LiteralPath $individual -Encoding UTF8
    $headers = Obter-HeadersAgente -PastaProjeto $pastaTeste -Computador "TI"
    Verificar ($headers.Count -eq 2 -and $headers["X-Inventory-Agent-Id"] -eq ("a" * 32))
    $testes++

    Deve-Falhar { Obter-HeadersAgente -PastaProjeto $pastaTeste -Computador "ESTACAO" }
    $testes++

    $credencial.chave = "invalida"
    $credencial | ConvertTo-Json | Set-Content -LiteralPath $individual -Encoding UTF8
    Deve-Falhar { Obter-HeadersAgente -PastaProjeto $pastaTeste -Computador "TI" }
    $testes++

    $credencial.chave = ("B" * 43) + "`n"
    $credencial | ConvertTo-Json | Set-Content -LiteralPath $individual -Encoding UTF8
    Deve-Falhar { Obter-HeadersAgente -PastaProjeto $pastaTeste -Computador "TI" }
    $testes++

    Set-Content -LiteralPath $individual -Value "json-invalido" -Encoding UTF8
    Deve-Falhar { Obter-HeadersAgente -PastaProjeto $pastaTeste -Computador "TI" }
    $testes++

    Write-Output "$testes testes PowerShell aprovados. Nenhuma coleta ou envio executado."
}
finally {
    # Remove apenas os arquivos conhecidos desta pasta temporaria exclusiva.
    foreach ($arquivoTeste in @($individual, $legado)) {
        if (Test-Path -LiteralPath $arquivoTeste) { Remove-Item -LiteralPath $arquivoTeste -Force }
    }
    if (Test-Path -LiteralPath $configTeste) { Remove-Item -LiteralPath $configTeste }
    if (Test-Path -LiteralPath $pastaTeste) { Remove-Item -LiteralPath $pastaTeste }
}
