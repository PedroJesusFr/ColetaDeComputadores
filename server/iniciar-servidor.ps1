
# Lanobrasil Inventory
# Inicializacao do servidor FastAPI - Versao corrigida

$ErrorActionPreference = "Stop"

$projeto = Split-Path $PSScriptRoot -Parent
# A tarefa Windows pode continuar cadastrada, mas nao disputa as portas com Docker.
# Remova este marcador apenas ao executar o procedimento de retorno ao Windows.
if (Test-Path -LiteralPath (Join-Path $projeto 'config\docker-ativo.json')) {
    exit 0
}
$python = Join-Path $projeto ".venv\Scripts\python.exe"

$pastaLogs = Join-Path $projeto "logs"
$arquivoLog = Join-Path $pastaLogs "servidor.log"

try {
    if (!(Test-Path $pastaLogs)) {
        New-Item -ItemType Directory -Path $pastaLogs -Force | Out-Null
    }

    Add-Content -Path $arquivoLog -Value (
        "===== Inicio: $(Get-Date) ====="
    )

    if (!(Test-Path $python)) {
        throw "Python nao encontrado: $python"
    }

    # Executar Uvicorn com redirecionamento nativo
    # Evita tratar logs INFO como erros do PowerShell
    $processo = Start-Process `
        -FilePath $python `
        -ArgumentList @(
            "executar_servidor.py"
        ) `
        -WorkingDirectory $PSScriptRoot `
        -RedirectStandardOutput (Join-Path $pastaLogs "stdout.log") `
        -RedirectStandardError (Join-Path $pastaLogs "stderr.log") `
        -PassThru `
        -Wait `
        -NoNewWindow

    Add-Content -Path $arquivoLog -Value (
        "Servidor encerrado. Codigo: $($processo.ExitCode)"
    )

    if ($processo.ExitCode -ne 0) {
        exit 1
    }
}
catch {
    Add-Content -Path $arquivoLog -Value (
        "ERRO: $($_.Exception.Message)"
    )
    exit 1
}
