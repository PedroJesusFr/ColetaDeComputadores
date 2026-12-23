
import json
import sqlite3
import time

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "inventory.db"


class EnvioRepetido(Exception):
    pass


class AutorizacaoInvalida(Exception):
    pass


class SolicitacaoInvalida(Exception):
    pass


def reservar_nonce(db, assinatura, computador):
    agora = int(time.time())
    if abs(agora - assinatura.timestamp) > 300:
        raise AutorizacaoInvalida()
    db.execute("DELETE FROM agente_nonces WHERE expira_em < ?", (agora,))
    registro = db.execute("SELECT computador FROM agentes WHERE id = ? AND revogado_em IS NULL",
                          (assinatura.agente_id,)).fetchone()
    if registro is None or registro["computador"] != computador:
        raise AutorizacaoInvalida()
    try:
        db.execute("INSERT INTO agente_nonces VALUES (?, ?, ?)",
                   (assinatura.agente_id, assinatura.nonce, assinatura.timestamp + 300))
    except sqlite3.IntegrityError as erro:
        raise EnvioRepetido() from erro


# ==========================================
# CONEXAO
# ==========================================

@contextmanager
def conectar():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    conexao = sqlite3.connect(DB_PATH, timeout=10)
    conexao.row_factory = sqlite3.Row

    try:
        with conexao:
            yield conexao
    finally:
        conexao.close()


# ==========================================
# INICIALIZACAO E MIGRACAO
# ==========================================

def iniciar_banco():
    with conectar() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS lotes_instalacao (
            id TEXT PRIMARY KEY, chave_hash TEXT NOT NULL, titulo TEXT NOT NULL,
            limite INTEGER NOT NULL, usados INTEGER NOT NULL DEFAULT 0,
            expira_em INTEGER NOT NULL, revogado INTEGER NOT NULL DEFAULT 0,
            criado_em TEXT NOT NULL, criado_por TEXT NOT NULL, sha256_zip TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS nonces_instalacao (
            lote_id TEXT NOT NULL, nonce TEXT NOT NULL, expira_em INTEGER NOT NULL,
            PRIMARY KEY(lote_id, nonce))''')
        db.execute('''CREATE TABLE IF NOT EXISTS cadastros_instalacao (
            id TEXT PRIMARY KEY, computador TEXT NOT NULL UNIQUE, lote_id TEXT NOT NULL,
            agente_id TEXT NOT NULL, chave_publica_hash TEXT NOT NULL,
            credencial_cifrada TEXT NOT NULL, criado_em TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS apelidos_computadores (
            computador TEXT PRIMARY KEY, apelido TEXT NOT NULL DEFAULT '',
            versao INTEGER NOT NULL DEFAULT 1, atualizado_em TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS usuarios_dashboard (
            id TEXT PRIMARY KEY, nome TEXT NOT NULL UNIQUE, senha_hash TEXT NOT NULL,
            perfil TEXT NOT NULL CHECK(perfil IN ('consulta','operador','administrador')),
            ativo INTEGER NOT NULL DEFAULT 1, versao INTEGER NOT NULL DEFAULT 1,
            criado_em TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS sessoes_dashboard (
            id_hash TEXT PRIMARY KEY, usuario_id TEXT NOT NULL, expira_em INTEGER NOT NULL,
            revogada INTEGER NOT NULL DEFAULT 0)''')
        db.execute('''CREATE TABLE IF NOT EXISTS limites_login (
            chave TEXT PRIMARY KEY, falhas INTEGER NOT NULL, inicio INTEGER NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS auditoria_dashboard (
            id INTEGER PRIMARY KEY AUTOINCREMENT, usuario_id TEXT,
            acao TEXT NOT NULL, alvo TEXT, registrado_em TEXT NOT NULL)''')

        # Datas informadas no dashboard, independentes das coletas do agente.
        db.execute('''CREATE TABLE IF NOT EXISTS historico_limpezas (
            id INTEGER PRIMARY KEY AUTOINCREMENT, computador TEXT NOT NULL,
            data_limpeza TEXT NOT NULL, observacao TEXT NOT NULL DEFAULT '',
            registrado_em TEXT NOT NULL)''')
        db.execute('''CREATE INDEX IF NOT EXISTS idx_limpeza_computador
            ON historico_limpezas(computador, id DESC)''')
        db.execute('''CREATE TABLE IF NOT EXISTS versoes_agente (
            versao INTEGER PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE,
            conteudo_hash TEXT NOT NULL UNIQUE, tamanho INTEGER NOT NULL, criado_em TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS agente_software (
            computador TEXT PRIMARY KEY, agente_id TEXT NOT NULL,
            versao INTEGER NOT NULL, contato_em INTEGER NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS atualizacoes_agente (
            id TEXT PRIMARY KEY, computador TEXT NOT NULL, agente_id TEXT NOT NULL,
            versao INTEGER NOT NULL, estado TEXT NOT NULL
                CHECK(estado IN ('pendente','em_execucao','concluido','falhou')),
            criado_em TEXT NOT NULL, finalizado_em TEXT, expira_em INTEGER, erro TEXT)''')
        db.execute('''CREATE UNIQUE INDEX IF NOT EXISTS idx_update_agente_ativo
            ON atualizacoes_agente(computador) WHERE estado IN ('pendente','em_execucao')''')

        # Credenciais aleatorias por dispositivo; nunca armazena a chave original.
        db.execute("""
            CREATE TABLE IF NOT EXISTS agentes (
                id TEXT PRIMARY KEY,
                computador TEXT NOT NULL UNIQUE,
                chave_hash TEXT NOT NULL,
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                revogado_em TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS agente_nonces (
                agente_id TEXT NOT NULL,
                nonce TEXT NOT NULL,
                expira_em INTEGER NOT NULL,
                PRIMARY KEY (agente_id, nonce)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_nonce_expira ON agente_nonces (expira_em)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS solicitacoes_coleta (
                id TEXT PRIMARY KEY, computador TEXT NOT NULL,
                estado TEXT NOT NULL CHECK (estado IN ('pendente','em_execucao','concluido','falhou')),
                criado_em INTEGER NOT NULL, iniciado_em INTEGER, finalizado_em INTEGER,
                expira_em INTEGER, agente_id TEXT, erro TEXT, historico_id INTEGER
            )
        """)
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_solicitacao_ativa
            ON solicitacoes_coleta(computador) WHERE estado IN ('pendente','em_execucao')""")
        db.execute("""CREATE TABLE IF NOT EXISTS agente_contatos (
            computador TEXT PRIMARY KEY, agente_id TEXT NOT NULL,
            ultimo_contato INTEGER NOT NULL, versao INTEGER NOT NULL)""")

        # Mantem a tabela original.
        db.execute("""
            CREATE TABLE IF NOT EXISTS computadores (
                nome TEXT PRIMARY KEY,
                sistema TEXT,
                ultima_coleta TEXT,
                recebido_em TEXT,
                inventario TEXT NOT NULL
            )
        """)

        # Historico de todas as coletas.
        db.execute("""
            CREATE TABLE IF NOT EXISTS historico_inventarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                computador TEXT NOT NULL,
                coletado_em TEXT,
                recebido_em TEXT NOT NULL,
                inventario TEXT NOT NULL
            )
        """)

        # Indice para consultar o historico rapidamente.
        db.execute("""
            CREATE INDEX IF NOT EXISTS
                idx_historico_computador
            ON historico_inventarios
                (computador, id DESC)
        """)

        # Preserva o inventario atual como registro inicial
        # quando o computador ainda nao possui historico.
        #
        # Importante: nao inventa coletas anteriores.
        db.execute("""
            INSERT INTO historico_inventarios (
                computador,
                coletado_em,
                recebido_em,
                inventario
            )
            SELECT
                c.nome,
                c.ultima_coleta,
                COALESCE(c.recebido_em, ''),
                c.inventario
            FROM computadores AS c
            WHERE NOT EXISTS (
                SELECT 1
                FROM historico_inventarios AS h
                WHERE h.computador = c.nome
            )
        """)


# ==========================================
# SALVAR INVENTARIO
# ==========================================

def salvar_inventario(dados, assinatura=None):
    nome = dados["computador"]["nome"].strip().upper()

    sistema = dados["sistema"].get("nome", "")
    ultima_coleta = dados.get("coletadoEm")
    recebido_em = datetime.now(timezone.utc).isoformat()

    inventario_json = json.dumps(
        dados,
        ensure_ascii=False
    )

    with conectar() as db:

        if assinatura is not None:
            reservar_nonce(db, assinatura, nome)

        solicitacao = None
        if dados.get("solicitacaoId"):
            if assinatura is None:
                raise SolicitacaoInvalida()
            solicitacao = db.execute("SELECT * FROM solicitacoes_coleta WHERE id = ? AND computador = ?",
                                     (dados["solicitacaoId"], nome)).fetchone()
            if solicitacao is None or solicitacao["estado"] == "pendente":
                raise SolicitacaoInvalida()
            if solicitacao["estado"] == "concluido":
                anterior = db.execute("SELECT inventario FROM historico_inventarios WHERE id = ?",
                                      (solicitacao["historico_id"],)).fetchone()
                if anterior and json.loads(anterior["inventario"]) == dados:
                    return nome  # Confirmacao perdida: nao duplica a mesma coleta manual.
                raise SolicitacaoInvalida()

        # 1. Registrar a coleta no historico.
        insercao = db.execute("""
            INSERT INTO historico_inventarios (
                computador,
                coletado_em,
                recebido_em,
                inventario
            )
            VALUES (?, ?, ?, ?)
        """, (
            nome,
            ultima_coleta,
            recebido_em,
            inventario_json
        ))

        if solicitacao is not None:
            agora = int(time.time())
            if (solicitacao["estado"] == "em_execucao" and solicitacao["agente_id"] == assinatura.agente_id
                    and solicitacao["expira_em"] >= agora):
                db.execute("""UPDATE solicitacoes_coleta SET estado='concluido', finalizado_em=?,
                    historico_id=?, erro=NULL WHERE id=?""", (agora, insercao.lastrowid, solicitacao["id"]))
            elif solicitacao["estado"] == "em_execucao":
                db.execute("""UPDATE solicitacoes_coleta SET estado='falhou', finalizado_em=?,
                    erro='Agente nao confirmou dentro do prazo' WHERE id=?""", (agora, solicitacao["id"]))

        # 2. Atualizar inventario mais recente.
        db.execute("""
            INSERT INTO computadores (
                nome,
                sistema,
                ultima_coleta,
                recebido_em,
                inventario
            )
            VALUES (?, ?, ?, ?, ?)

            ON CONFLICT(nome) DO UPDATE SET
                sistema = excluded.sistema,
                ultima_coleta = excluded.ultima_coleta,
                recebido_em = excluded.recebido_em,
                inventario = excluded.inventario
        """, (
            nome,
            sistema,
            ultima_coleta,
            recebido_em,
            inventario_json
        ))

    return nome


# ==========================================
# LISTAR COMPUTADORES
# ==========================================

def listar_computadores():
    with conectar() as db:
        registros = db.execute("""
            SELECT
                nome,
                sistema,
                ultima_coleta,
                recebido_em
            FROM computadores
            ORDER BY nome
        """).fetchall()

    return [dict(registro) for registro in registros]


# ==========================================
# INVENTARIO ATUAL
# ==========================================

def obter_computador(nome):
    with conectar() as db:
        registro = db.execute("""
            SELECT inventario
            FROM computadores
            WHERE nome = ?
        """, (nome.strip().upper(),)).fetchone()

    if registro is None:
        return None

    return json.loads(registro["inventario"])


# ==========================================
# HISTORICO DE INVENTARIOS
# ==========================================

def listar_historico(nome, limite=50):
    nome = nome.strip().upper()
    limite = max(1, min(int(limite), 100))

    with conectar() as db:
        registros = db.execute("""
            SELECT
                id,
                computador,
                coletado_em,
                recebido_em
            FROM historico_inventarios
            WHERE computador = ?
            ORDER BY id DESC
            LIMIT ?
        """, (nome, limite)).fetchall()

    return [dict(registro) for registro in registros]


# ==========================================
# DETALHES DE UMA COLETA ANTERIOR
# ==========================================

def obter_inventario_historico(nome, historico_id):
    with conectar() as db:
        registro = db.execute("""
            SELECT inventario
            FROM historico_inventarios
            WHERE computador = ?
              AND id = ?
        """, (
            nome.strip().upper(),
            historico_id
        )).fetchone()

    if registro is None:
        return None

    return json.loads(registro["inventario"])

# ==========================================
# COMPARACAO DE INVENTARIOS
# ==========================================

def normalizar_lista(itens, campos):
    """
    Seleciona os campos relevantes e ordena a lista
    para evitar diferenças apenas pela ordem.
    """
    resultado = []

    for item in itens or []:
        resultado.append({
            campo: item.get(campo)
            for campo in campos
        })

    return sorted(
        resultado,
        key=lambda item: json.dumps(
            item,
            sort_keys=True,
            ensure_ascii=False
        )
    )


def disco_usb(disco):
    # Alguns controladores informam SCSI mesmo para um dispositivo USB.
    return (
        str(disco.get("interface") or "").strip().upper() == "USB"
        or "USB" in str(disco.get("modelo") or "").upper().split()
    )


def extrair_hardware(inventario):
    """
    Retorna apenas informações relevantes
    para identificar mudanças no dispositivo.
    """
    sistema = inventario.get("sistema") or {}
    memoria = inventario.get("memoria") or {}
    placa = inventario.get("placaMae") or {}
    bios = inventario.get("bios") or {}
    computador = inventario.get("computador") or {}

    return {
        "Sistema operacional": {
            "nome": sistema.get("nome"),
            "versao": sistema.get("versao"),
            "arquitetura": sistema.get("arquitetura")
        },
        "Computador": {
            "fabricante": computador.get("fabricante"),
            "modelo": computador.get("modelo")
        },
        "Processadores": normalizar_lista(
            inventario.get("processadores"),
            ["modelo", "nucleos", "threads"]
        ),
        "Memoria RAM": {
            "totalGB": memoria.get("totalGB"),
            "modulos": normalizar_lista(
                memoria.get("modulos"),
                [
                    "capacidadeGB",
                    "fabricante",
                    "velocidadeMHz",
                    "tipoSMBIOS"
                ]
            )
        },
        "Discos": normalizar_lista(
            [d for d in inventario.get("discos") or [] if not disco_usb(d)],
            ["modelo", "tamanhoGB", "interface", "serial"]
        ),
        "Discos USB externos": normalizar_lista(
            [d for d in inventario.get("discos") or [] if disco_usb(d)],
            ["modelo", "tamanhoGB", "interface", "serial"]
        ),
        "Placa-mae": {
            "fabricante": placa.get("fabricante"),
            "modelo": placa.get("modelo")
        },
        "BIOS": {
            "versao": bios.get("versao"),
            "serial": bios.get("serial")
        }
    }


def comparar_inventarios(nome):
    """
    Compara as duas ultimas coletas registradas
    de um computador.
    """
    nome = nome.strip().upper()

    with conectar() as db:
        registros = db.execute("""
            SELECT
                id,
                coletado_em,
                inventario
            FROM historico_inventarios
            WHERE computador = ?
            ORDER BY id DESC
            LIMIT 2
        """, (nome,)).fetchall()

    if len(registros) < 2:
        return {
            "computador": nome,
            "comparavel": False,
            "mensagem": "Sao necessarias duas coletas.",
            "alteracoes": []
        }

    atual = registros[0]
    anterior = registros[1]

    hardware_atual = extrair_hardware(
        json.loads(atual["inventario"])
    )

    hardware_anterior = extrair_hardware(
        json.loads(anterior["inventario"])
    )

    alteracoes = []

    for componente in hardware_atual:
        valor_atual = hardware_atual[componente]
        valor_anterior = hardware_anterior[componente]

        if valor_atual != valor_anterior:
            alteracoes.append({
                "componente": componente,
                "tipo": "periferico_usb" if componente == "Discos USB externos" else "configuracao",
                "antes": valor_anterior,
                "depois": valor_atual
            })

    return {
        "computador": nome,
        "comparavel": True,
        "coleta_anterior": {
            "id": anterior["id"],
            "data": anterior["coletado_em"]
        },
        "coleta_atual": {
            "id": atual["id"],
            "data": atual["coletado_em"]
        },
        "houve_alteracoes": len(alteracoes) > 0,
        "total_alteracoes": len(alteracoes),
        "alteracoes": alteracoes
    }
