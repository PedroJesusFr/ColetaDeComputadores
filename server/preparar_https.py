"""Gera chave protegida e CSR; nao emite certificados nem instala confianca."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from gerenciar_agentes import criar_arquivo_protegido


def localizar_openssl():
    caminho = shutil.which("openssl")
    if caminho:
        return caminho
    git_openssl = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/usr/bin/openssl.exe"
    if git_openssl.is_file():
        return str(git_openssl)
    raise RuntimeError("OpenSSL nao encontrado; informe --openssl")


def executar_openssl(openssl, *argumentos):
    # A chave privada pode estar no stdout: nunca encaminha essas saidas ao console.
    resultado = subprocess.run([str(openssl), *map(str, argumentos)], capture_output=True, timeout=30)
    if resultado.returncode:
        raise RuntimeError("OpenSSL nao concluiu a operacao; nenhum segredo foi exibido")
    return resultado.stdout


def salvar_novo(caminho, conteudo):
    fd = criar_arquivo_protegido(Path(caminho).absolute())
    with os.fdopen(fd, "wb") as arquivo:
        arquivo.write(conteudo)
        arquivo.flush()
        os.fsync(arquivo.fileno())


def preparar(hostname, pasta, openssl=None):
    hostname = hostname.lower()
    if len(hostname) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in hostname.split(".")
    ):
        raise ValueError("Nome DNS invalido")
    openssl = openssl or localizar_openssl()
    pasta = Path(pasta).absolute()
    pasta.mkdir(parents=True, exist_ok=True)
    chave = pasta / "server-key.pem"
    csr = pasta / "server-request.csr"
    if chave.exists() or csr.exists():
        raise FileExistsError("Chave ou solicitacao ja existe; arquivos preservados")
    criados = []
    try:
        material = executar_openssl(openssl, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072")
        salvar_novo(chave, material)
        criados.append(chave)
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "request.cnf"
            config.write_text("[req]\ndistinguished_name=dn\n[dn]\n", encoding="ascii")
            solicitacao = executar_openssl(openssl, "req", "-new", "-sha256", "-key", chave,
                "-config", config, "-subj", f"/CN={hostname}",
                "-addext", f"subjectAltName=DNS:{hostname}",
                "-addext", "extendedKeyUsage=serverAuth",
                "-addext", "keyUsage=critical,digitalSignature,keyEncipherment")
        salvar_novo(csr, solicitacao)
        criados.append(csr)
        executar_openssl(openssl, "req", "-in", csr, "-verify", "-noout")
        return chave, csr
    except BaseException:
        for arquivo in criados:
            arquivo.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description="Preparar chave privada e solicitacao de certificado HTTPS")
    parser.add_argument("--hostname", default="TI.lanobrasil.local")
    parser.add_argument("--saida", type=Path, default=Path(__file__).resolve().parent.parent / "config/tls")
    parser.add_argument("--openssl")
    args = parser.parse_args()
    try:
        chave, csr = preparar(args.hostname, args.saida, args.openssl)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print("Preparacao nao concluida. Confira nome, permissoes, OpenSSL e arquivos existentes.", file=sys.stderr)
        return 1
    print(f"Solicitacao publica para enviar a autoridade certificadora: {csr}")
    print(f"Chave privada protegida, manter somente no servidor: {chave}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
