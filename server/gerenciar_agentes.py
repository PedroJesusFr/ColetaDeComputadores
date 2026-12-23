"""Administracao local. Chaves sao exportadas em arquivo protegido, nunca no console."""

import argparse
import csv
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from agentes import gerar_credencial, listar_agentes, registrar_credencial, revogar_agente
from database import iniciar_banco


def criar_arquivo_protegido(caminho):
    """Cria sem sobrescrever; no Windows aplica a DACL no proprio CreateFile."""
    if os.name != "nt":
        return os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)

    import ctypes
    from ctypes import wintypes
    import msvcrt

    whoami = Path(os.environ["SystemRoot"]) / "System32" / "whoami.exe"
    output = subprocess.run([str(whoami), "/user", "/fo", "csv", "/nh"],
                            check=True, capture_output=True, text=True).stdout
    sid = next(csv.reader(io.StringIO(output)))[1]
    if not sid.startswith("S-1-") or any(c not in "S-0123456789" for c in sid):
        raise RuntimeError("Nao foi possivel identificar o usuario local")

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", wintypes.LPVOID),
                    ("bInheritHandle", wintypes.BOOL)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                        ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.DWORD)]
    convert.restype = wintypes.BOOL
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       ctypes.POINTER(SecurityAttributes), wintypes.DWORD,
                       wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    kernel.LocalFree.argtypes = [wintypes.LPVOID]
    kernel.LocalFree.restype = wintypes.LPVOID
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL

    descriptor = wintypes.LPVOID()
    # Somente usuario executor, SYSTEM e administradores locais. Sem heranca.
    sddl = f"D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;{sid})"
    if not convert(sddl, 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        attrs = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
        # CREATE_NEW + compartilhamento zero: nao segue nem sobrescreve arquivo existente.
        handle = create(str(caminho), 0x40000000, 0, ctypes.byref(attrs), 1, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.LocalFree(descriptor)
    try:
        return msvcrt.open_osfhandle(handle, os.O_WRONLY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise


def provisionar(nome, caminho, substituir=False):
    credencial = gerar_credencial(nome)
    caminho = Path(caminho).absolute()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd = criar_arquivo_protegido(caminho)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as arquivo:
            json.dump(credencial, arquivo, ensure_ascii=False, indent=2)
            arquivo.write("\n")
            arquivo.flush()
            os.fsync(arquivo.fileno())
        # Somente troca a chave no banco depois de exportar com sucesso.
        registrar_credencial(credencial, substituir=substituir)
    except BaseException:
        caminho.unlink(missing_ok=True)
        raise
    return caminho


def executar(argv=None):
    parser = argparse.ArgumentParser(description="Administracao local dos agentes de inventario")
    comandos = parser.add_subparsers(dest="acao", required=True)
    comandos.add_parser("listar")
    for acao in ("criar", "rotacionar", "revogar"):
        comando = comandos.add_parser(acao)
        comando.add_argument("computador")
        if acao != "revogar":
            comando.add_argument("--saida", type=Path, required=True,
                                 help="Novo arquivo JSON; nao sobrescreve arquivos existentes")
    args = parser.parse_args(argv)
    try:
        iniciar_banco()
        if args.acao == "listar":
            print(json.dumps(listar_agentes(), ensure_ascii=False, indent=2))
        elif args.acao == "revogar":
            if not revogar_agente(args.computador):
                raise ValueError("Agente nao encontrado ou ja revogado")
            print("Credencial revogada.")
        else:
            caminho = provisionar(args.computador, args.saida, args.acao == "rotacionar")
            print(f"Credencial gravada em arquivo protegido: {caminho}")
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.SubprocessError):
        # Erros de bibliotecas nunca imprimem a credencial ou consultas SQL.
        print("Operacao nao concluida. Verifique cadastro, permissao e caminho de saida.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(executar())
