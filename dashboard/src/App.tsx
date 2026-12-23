
import { useCallback, useEffect, useState, type KeyboardEvent } from 'react'
import Comparacao from './Comparacao'
import Especificacoes, { ResumoHardware } from './Especificacoes'
import AtualizacaoDispositivo from './AtualizacaoDispositivo'
import Icone from './Icone'
import Limpezas from './Limpezas'
import Agentes from './Agentes'
import { useAutenticacao } from './authContexto'
import { apiLocal } from './apiLocal'
import EditorApelido, { type Apelido } from './EditorApelido'
import './App.css'

// ==========================================
// TIPOS
// ==========================================

interface Computador {
  nome: string
  sistema: string
  ultima_coleta: string | null
  recebido_em: string | null
}

interface ComputadorAD {
  nome: string
  sistema: string
  tipo: 'Estacao' | 'Servidor'
  habilitadoAD: boolean
  ultimoLogon: string | null
}

interface RespostaAD {
  dominio: string
  dataConsulta: string
  total: number
  computadores: ComputadorAD[]
}

type SituacaoColeta = 'atualizado' | 'atrasado' | 'pendente' | 'indefinido'

const LIMITE_DIAS_COLETA = 8
const LIMITE_MS_COLETA = LIMITE_DIAS_COLETA * 24 * 60 * 60 * 1000

function situacaoColeta(ultimaColeta: string | null, temInventario: boolean, agora: number): SituacaoColeta {
  if (!temInventario) return 'pendente'
  if (!ultimaColeta) return 'indefinido'

  const instante = new Date(ultimaColeta).getTime()
  if (!Number.isFinite(instante) || instante > agora) return 'indefinido'

  return agora - instante > LIMITE_MS_COLETA ? 'atrasado' : 'atualizado'
}

interface ComputadorLista {
  nome: string
  sistema: string
  tipo: string
  ultima_coleta: string | null
  ultimoLogon: string | null
  inventariado: boolean
  situacao: SituacaoColeta
  habilitadoAD: boolean | null
}

export interface Inventario {
  computador: {
    nome: string
    dominio: string
    fabricante: string
    modelo: string
  }
  sistema: {
    nome: string
    versao: string
    arquitetura: string
  }
  processadores: {
    modelo: string
    nucleos: number
    threads: number
  }[]
  memoria: {
    totalGB: number
    modulos: {
      capacidadeGB: number
      fabricante: string
      velocidadeMHz: number
      tipoSMBIOS: number
    }[]
  }
  discos: {
    modelo: string
    tamanhoGB: number
    interface: string
    serial: string
  }[]
  unidades: {
    letra: string
    totalGB: number
    livreGB: number
  }[]
  placaMae: {
    fabricante: string
    modelo: string
  }
  bios: {
    versao: string
    serial: string
  }
  coletadoEm: string
  rede?: {
    estado: 'coletado' | 'parcial' | 'indisponivel'
    adaptadores: { nome: string; descricao: string; tipo: string; mac?: string | null; ipv4: string[]; ipv6: string[] }[]
  }
}

// ==========================================
// FUNCOES AUXILIARES
// ==========================================

function formatarData(data: string | null) {
  if (!data) return 'Não informado'

  const valor = new Date(data)

  if (Number.isNaN(valor.getTime())) {
    return 'Data inválida'
  }

  return valor.toLocaleString('pt-BR', {
    timeZone: 'America/Sao_Paulo',
    dateStyle: 'short',
    timeStyle: 'short',
  })
}


function App() {
  const { usuario, sair } = useAutenticacao()
  const podeAdministrar = usuario.permissoes.includes('administrar_agentes')
  const podeEditarApelidos = usuario.permissoes.includes('editar_apelido')
  const [apelidos, setApelidos] = useState<Record<string, Apelido>>({})
  const [apelidosCarregados, setApelidosCarregados] = useState(false)
  const [erroApelidos, setErroApelidos] = useState('')
  const [revisaoApelidos, setRevisaoApelidos] = useState(0)
  const [editandoApelido, setEditandoApelido] = useState<string | null>(null)
  const [mensagemApelido, setMensagemApelido] = useState('')
  const [computadores, setComputadores] = useState<Computador[]>([])
  const [dadosAD, setDadosAD] = useState<RespostaAD | null>(null)

  const [inventario, setInventario] = useState<Inventario | null>(null)
  const [revisaoComparacao, setRevisaoComparacao] = useState(0)
  const [atualizacao, setAtualizacao] = useState(0)

  const atualizarInventarioConcluido = useCallback(async (nome: string) => {
    const dados = await apiLocal<Inventario>(`/api/computadores/${encodeURIComponent(nome)}`)
    setInventario(atual => atual?.computador.nome === nome ? dados : atual)
    setRevisaoComparacao(valor => valor + 1)
    setAtualizacao(valor => valor + 1)
  }, [])
  const [agora, setAgora] = useState(() => Date.now())
  const [pagina, setPagina] = useState(1)
  const [secao, setSecao] = useState<'computadores' | 'limpezas' | 'agentes'>('computadores')
  const [abaDetalhe, setAbaDetalhe] = useState<'hardware' | 'alteracoes'>('hardware')
  const [busca, setBusca] = useState('')
  const [filtroTipo, setFiltroTipo] = useState('Todos')
  const [filtroInventario, setFiltroInventario] = useState('Todos')

  const [carregando, setCarregando] = useState(true)
  const [carregandoDetalhe, setCarregandoDetalhe] = useState(false)

  const [erro, setErro] = useState('')
  const [erroAD, setErroAD] = useState('')
  const [erroDetalhe, setErroDetalhe] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    apiLocal<{ apelidos: Apelido[] }>('/api/apelidos', 'GET', undefined, controller.signal)
      .then(dados => { if (!controller.signal.aborted) {
        setApelidos(Object.fromEntries(dados.apelidos.map(item => [item.computador, item])))
        setApelidosCarregados(true); setErroApelidos('')
      } })
      .catch(() => { if (!controller.signal.aborted) setErroApelidos('Não foi possível carregar os apelidos. Exibindo os nomes reais; tente atualizar a lista.') })
    return () => controller.abort()
  }, [atualizacao, revisaoApelidos])

  function apelidoDe(nome: string) { return apelidos[nome.toUpperCase()]?.apelido ?? '' }
  const nomesExibicao = Object.fromEntries(Object.entries(apelidos).map(([nome, registro]) => [nome, registro.apelido]))

  function abrirApelido(nome: string) {
    if (!podeEditarApelidos || !apelidosCarregados || erroApelidos) return
    setMensagemApelido(''); setEditandoApelido(nome)
  }

  function salvarApelido(registro: Apelido) {
    setApelidos(atuais => ({ ...atuais, [registro.computador]: registro }))
    setEditandoApelido(null)
    setMensagemApelido(registro.apelido ? `Apelido de ${registro.computador} salvo.` : `Apelido de ${registro.computador} removido.`)
  }

  // ========================================
  // CARREGAMENTO INICIAL
  // ========================================

  useEffect(() => {
    const controller = new AbortController()

    async function carregarDados() {
      setCarregando(true)
      setErro('')
      setErroAD('')

      const [resultadoInventarios, resultadoAD] =
        await Promise.allSettled([
          apiLocal<unknown>('/api/computadores', 'GET', undefined, controller.signal).then(dados => {

            if (!Array.isArray(dados)) {
              throw new Error('Formato inválido de inventários')
            }

            return dados as Computador[]
          }),

          apiLocal<unknown>('/api/computadores-ad', 'GET', undefined, controller.signal).then(dados => {

            if (
              !dados ||
              typeof dados !== 'object' ||
              !('computadores' in dados) ||
              !Array.isArray(dados.computadores)
            ) {
              throw new Error('Formato inválido do AD')
            }

            return dados as RespostaAD
          }),
        ])

      if (controller.signal.aborted) return

      if (resultadoInventarios.status === 'fulfilled') {
        setComputadores(resultadoInventarios.value)
        setErro('')
      } else {
        console.error(resultadoInventarios.reason)
        setErro('Não foi possível carregar os inventários.')
      }

      if (resultadoAD.status === 'fulfilled') {
        setDadosAD(resultadoAD.value)
        setErroAD('')
      } else {
        console.error(resultadoAD.reason)
        setErroAD('Não foi possível carregar a lista do Active Directory.')
      }

      setAgora(Date.now())
      setCarregando(false)
    }

    void carregarDados()

    return () => controller.abort()
  }, [atualizacao])

  // ========================================
  // DETALHES DO COMPUTADOR
  // ========================================

  async function abrirDetalhes(nome: string) {
    setErroDetalhe('')
    setCarregandoDetalhe(true)

    try {
      const dados = await apiLocal<Inventario>(`/api/computadores/${encodeURIComponent(nome)}`)

      setAbaDetalhe('hardware')
      setInventario(dados)
      window.scrollTo({ top: 0 })
    } catch (error) {
      console.error(error)
      setErroDetalhe(
        `Não foi possível abrir o inventário de ${nome}.`
      )
    } finally {
      setCarregandoDetalhe(false)
    }
  }

  function voltar() {
    setInventario(null)
    setErroDetalhe('')
    window.scrollTo({ top: 0 })
  }

  function atualizarDados() {
    if (carregando) return
    setAtualizacao(valor => valor + 1)
  }

  // ========================================
  // INTEGRACAO AD + INVENTARIOS
  // ========================================

  const inventariosPorNome = new Map(
    computadores.map(pc => [
      pc.nome.toUpperCase(),
      pc,
    ])
  )


  const nomesAD = new Set(
    (dadosAD?.computadores ?? []).map(pc =>
      pc.nome.toUpperCase()
    )
  )

  const todosComputadores: ComputadorLista[] = [
    ...(dadosAD?.computadores ?? []).map(pc => {
      const inventarioPC = inventariosPorNome.get(
        pc.nome.toUpperCase()
      )

      return {
        nome: pc.nome,
        sistema: inventarioPC?.sistema ?? pc.sistema,
        tipo: pc.tipo,
        ultima_coleta: inventarioPC?.ultima_coleta ?? null,
        ultimoLogon: pc.ultimoLogon,
        inventariado: Boolean(inventarioPC),
        situacao: situacaoColeta(inventarioPC?.ultima_coleta ?? null, Boolean(inventarioPC), agora),
        habilitadoAD: pc.habilitadoAD,
      }
    }),

    ...computadores
      .filter(pc => !nomesAD.has(pc.nome.toUpperCase()))
      .map(pc => ({
        nome: pc.nome,
        sistema: pc.sistema,
        tipo: 'Fora do AD',
        ultima_coleta: pc.ultima_coleta,
        ultimoLogon: null,
        inventariado: true,
        situacao: situacaoColeta(pc.ultima_coleta, true, agora),
        habilitadoAD: null,
      })),
  ]

  todosComputadores.sort((a, b) =>
    (apelidoDe(a.nome) || a.nome).localeCompare(apelidoDe(b.nome) || b.nome, 'pt-BR') || a.nome.localeCompare(b.nome, 'pt-BR')
  )

  const filtrados = todosComputadores.filter(pc => {
    const termo = busca.trim().toLowerCase()

    const correspondeBusca =
      pc.nome.toLowerCase().includes(termo) ||
      apelidoDe(pc.nome).toLowerCase().includes(termo) ||
      pc.sistema.toLowerCase().includes(termo) ||
      pc.tipo.toLowerCase().includes(termo)

    const correspondeTipo =
      filtroTipo === 'Todos' ||
      (filtroTipo === 'Estacoes' && pc.tipo === 'Estacao') ||
      (filtroTipo === 'Servidores' && pc.tipo === 'Servidor') ||
      (filtroTipo === 'ForaAD' && pc.tipo === 'Fora do AD')

    const correspondeInventario =
      filtroInventario === 'Todos' ||
      (filtroInventario === 'Inventariados' && pc.inventariado) ||
      (filtroInventario === 'Atualizados' && pc.situacao === 'atualizado') ||
      (filtroInventario === 'Atrasados' && pc.situacao === 'atrasado') ||
      (filtroInventario === 'Pendentes' && pc.situacao === 'pendente') ||
      (filtroInventario === 'Indefinidos' && pc.situacao === 'indefinido')

    return correspondeBusca && correspondeTipo && correspondeInventario
  })

  const totalInventariados = todosComputadores.filter(
    pc => pc.inventariado
  ).length

  const totalPendentes =
    todosComputadores.length - totalInventariados

  const totalAtualizados = todosComputadores.filter(pc => pc.situacao === 'atualizado').length
  const totalAtrasados = todosComputadores.filter(pc => pc.situacao === 'atrasado').length
  const totalIndefinidos = todosComputadores.filter(pc => pc.situacao === 'indefinido').length

  const totalServidores = todosComputadores.filter(
    pc => pc.tipo === 'Servidor'
  ).length


  const totalPaginas = Math.max(1, Math.ceil(filtrados.length / 12))
  const paginaAtual = Math.min(pagina, totalPaginas)
  const inicio = (paginaAtual - 1) * 12
  const haFiltros = Boolean(busca || filtroTipo !== 'Todos' || filtroInventario !== 'Todos')

  function limparFiltros() {
    setBusca('')
    setFiltroTipo('Todos')
    setFiltroInventario('Todos')
    setPagina(1)
  }

  function navegarAbas(event: KeyboardEvent<HTMLDivElement>) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const indice = event.key === 'Home' ? 0 : event.key === 'End' ? 1 : abaDetalhe === 'hardware' ? 1 : 0
    setAbaDetalhe(indice === 0 ? 'hardware' : 'alteracoes')
    event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]')[indice]?.focus()
  }

  const indicadores = [
    { titulo: 'Computadores', valor: erroAD ? null : todosComputadores.length, nota: 'Dispositivos identificados', icone: 'computador' as const, filtro: 'Todos', cor: 'azul' },
    { titulo: 'Com inventário', valor: erro ? null : totalInventariados, nota: 'Com coleta registrada', icone: 'verificar' as const, filtro: 'Inventariados', cor: 'verde' },
    { titulo: 'Aguardando coleta', valor: erro || erroAD ? null : totalPendentes, nota: 'Ainda sem inventário', icone: 'relogio' as const, filtro: 'Pendentes', cor: 'ambar' },
    { titulo: 'Coletas atrasadas', valor: erro ? null : totalAtrasados, nota: `Há mais de ${LIMITE_DIAS_COLETA} dias`, icone: 'alerta' as const, filtro: 'Atrasados', cor: 'vermelho' },
  ]

  return (
    <div className="app">
      <a className="pular-conteudo" href="#conteudo-principal">Ir para o conteúdo</a>
      <header className="cabecalho-app">
        <div className="marca"><strong>Inventário</strong></div>
        <nav aria-label="Navegação principal">
          <button className={`nav-item ${secao === 'computadores' ? 'ativo' : ''}`} onClick={() => { setSecao('computadores'); voltar() }} aria-current={secao === 'computadores' ? 'page' : undefined}><Icone nome="computador" />Computadores</button>
          <button className={`nav-item ${secao === 'limpezas' ? 'ativo' : ''}`} onClick={() => { setSecao('limpezas'); voltar() }} aria-current={secao === 'limpezas' ? 'page' : undefined}><Icone nome="relogio" />Última limpeza</button>
          {podeAdministrar && <button className={`nav-item ${secao === 'agentes' ? 'ativo' : ''}`} onClick={() => { setSecao('agentes'); voltar() }} aria-current={secao === 'agentes' ? 'page' : undefined}><Icone nome="servidor" />Agentes</button>}
        </nav>
        <div className="usuario-sessao"><span>{usuario.nome} <small>{usuario.perfil}</small></span><button className="botao-secundario" onClick={() => void sair()}>Sair</button></div>
      </header>
      <div className="area-principal">
        <div className="topbar"><div className="breadcrumb"><Icone nome="grade" /><span>Inventário</span><span className="separador">/</span><strong>{secao === 'agentes' ? 'Agentes' : secao === 'limpezas' ? 'Última limpeza' : inventario ? (apelidoDe(inventario.computador.nome) || inventario.computador.nome) : 'Computadores'}</strong></div></div>
        <main className="conteudo" id="conteudo-principal">
          {erroApelidos && <p className="erro" role="alert">{erroApelidos}</p>}
          {mensagemApelido && <p className="comparacao-sem-alteracoes" role="status">{mensagemApelido}</p>}
          {secao === 'agentes' && podeAdministrar ? <Agentes apelidos={nomesExibicao} /> : secao === 'limpezas' ? <Limpezas apelidos={nomesExibicao} computadores={todosComputadores.map(pc => pc.nome)} carregandoComputadores={carregando} avisoComputadores={Boolean(erro || erroAD)} /> : !inventario ? <>
            <header className="cabecalho cabecalho-lista"><div><span className="subtitulo">VISÃO GERAL</span><h1>Computadores</h1><p>Seu inventário de hardware, organizado em um só lugar.</p></div>
              <button className="botao-secundario" onClick={atualizarDados} disabled={carregando} title="Recarrega os dados recebidos; não solicita uma nova coleta"><Icone nome="atualizar" className={carregando ? 'girando' : ''} />{carregando ? 'Atualizando...' : 'Atualizar lista'}</button>
            </header>
            <section className="indicadores" aria-label="Resumo do inventário">
              {indicadores.map(item => <button key={item.titulo} className={`indicador ${item.cor} ${filtroInventario === item.filtro ? 'selecionado' : ''}`} aria-pressed={filtroInventario === item.filtro}
                onClick={() => { if (item.filtro === 'Todos') limparFiltros(); else { setFiltroInventario(item.filtro); setPagina(1) } }}>
                <div className="indicador-topo"><span>{item.titulo}</span><span className="indicador-icone"><Icone nome={item.icone} /></span></div>
                <strong>{carregando || item.valor === null ? '—' : item.valor}</strong><small>{item.nota}<Icone nome="seta" /></small>
              </button>)}
            </section>
            <div className="contexto-inventario">
              <span><span className="ponto verde" />{erro || carregando ? '—' : totalAtualizados} coletas em dia</span>
              <span><Icone nome="servidor" />{erroAD || carregando ? '—' : totalServidores} servidores no domínio</span>
              {totalIndefinidos > 0 && !erro && <button className="link-texto" onClick={() => { setFiltroInventario('Indefinidos'); setPagina(1) }}>{totalIndefinidos} com data desconhecida</button>}
              {dadosAD && <span className="dominio">{dadosAD.dominio}</span>}
            </div>
            {erro && <p className="erro" role="alert">{erro}</p>}{erroAD && <p className="erro" role="alert">{erroAD}</p>}
            <section className="painel painel-listagem" aria-labelledby="titulo-listagem">
              <div className="painel-header"><div><h2 id="titulo-listagem">Todos os dispositivos <span className="contagem">{carregando ? '—' : filtrados.length}</span></h2><p>Encontre um computador e consulte suas especificações.</p></div><span className="legenda-coleta"><Icone nome="relogio" />Coleta semanal</span></div>
              <div className="barra-filtros">
                <div className="campo-busca"><label htmlFor="busca-computador">Pesquisar dispositivo</label><div className="input-icone"><Icone nome="busca" /><input id="busca-computador" type="search" placeholder="Nome, apelido, sistema ou tipo..." value={busca} onChange={e => { setBusca(e.target.value); setPagina(1) }} /></div></div>
                <div className="campo-filtro"><label htmlFor="filtro-tipo">Tipo de dispositivo</label><select id="filtro-tipo" value={filtroTipo} onChange={e => { setFiltroTipo(e.target.value); setPagina(1) }}><option value="Todos">Todos os tipos</option><option value="Estacoes">Estações</option><option value="Servidores">Servidores</option><option value="ForaAD">Fora do AD</option></select></div>
                <div className="campo-filtro"><label htmlFor="filtro-inventario">Situação do inventário</label><select id="filtro-inventario" value={filtroInventario} onChange={e => { setFiltroInventario(e.target.value); setPagina(1) }}><option value="Todos">Todas as situações</option><option value="Inventariados">Com inventário</option><option value="Atualizados">Atualizados</option><option value="Atrasados">Atrasados</option><option value="Pendentes">Pendentes</option><option value="Indefinidos">Data desconhecida</option></select></div>
                {haFiltros && <button className="limpar-filtros" onClick={limparFiltros}>Limpar filtros</button>}
              </div>
              {erroDetalhe && <p className="erro" role="alert">{erroDetalhe}</p>}
              {carregandoDetalhe && <p className="aviso-carregamento" role="status">Abrindo especificações do dispositivo...</p>}
              {carregando ? <div className="carregamento" role="status"><Icone nome="atualizar" className="girando" /><span>Carregando seus dispositivos...</span></div> : filtrados.length === 0 ? <div className="vazio"><span className="vazio-icone"><Icone nome="busca" /></span><h3>Nenhum dispositivo encontrado</h3><p>{haFiltros ? 'Tente outro termo ou remova os filtros aplicados.' : 'Os computadores aparecerão aqui quando forem identificados na rede.'}</p>{haFiltros && <button className="botao-secundario" onClick={limparFiltros}>Limpar filtros</button>}</div> : <>
                <div className="tabela-wrapper"><table><caption className="sr-only">Computadores e situação das Últimas coletas</caption><thead><tr><th scope="col">Dispositivo</th><th scope="col">Sistema operacional</th><th scope="col">Última coleta</th><th scope="col">Inventário</th><th scope="col"><span className="sr-only">Ações</span></th></tr></thead><tbody>
                  {filtrados.slice(inicio, inicio + 12).map(pc => <tr key={pc.nome}>
                    <td><div className="dispositivo-celula"><span className="dispositivo-icone"><Icone nome={pc.tipo === 'Servidor' ? 'servidor' : 'computador'} /></span><div className="nome-exibicao"><strong>{apelidoDe(pc.nome) || pc.nome}</strong><small>{apelidoDe(pc.nome) && `${pc.nome} · `}{pc.tipo === 'Estacao' ? 'Estação' : pc.tipo}</small></div></div></td>
                    <td className="sistema-celula">{pc.sistema || 'Não informado'}</td><td className="data-celula">{pc.ultima_coleta ? formatarData(pc.ultima_coleta) : 'Sem coleta'}</td>
                    <td><span className={erro ? 'status-indefinido' : ({ atualizado: 'status', atrasado: 'status-atrasado', indefinido: 'status-indefinido', pendente: 'status-pendente' }[pc.situacao])}><span className="ponto" />{erro ? 'Indisponível' : ({ atualizado: 'Atualizado', atrasado: 'Atrasado', indefinido: 'Data desconhecida', pendente: 'Pendente' }[pc.situacao])}</span></td>
                    <td className="acao-celula">{pc.inventariado && !erro ? <button className="botao-detalhes" disabled={carregandoDetalhe} onClick={() => void abrirDetalhes(pc.nome)} aria-label={`Ver detalhes de ${pc.nome}`}>Ver detalhes<Icone nome="seta" /></button> : <span className="sem-inventario">{erro ? 'Indisponível' : 'Aguardando coleta'}</span>}{podeEditarApelidos && <button className="botao-apelido" disabled={!apelidosCarregados || Boolean(erroApelidos)} onClick={() => abrirApelido(pc.nome)} aria-label={`Editar apelido de ${pc.nome}`}>Apelido</button>}</td>
                  </tr>)}
                </tbody></table></div>
                <div className="paginacao"><span>Mostrando <strong>{inicio + 1}–{Math.min(inicio + 12, filtrados.length)}</strong> de <strong>{filtrados.length}</strong> dispositivos</span><div><button className="botao-pagina" disabled={paginaAtual <= 1} onClick={() => setPagina(paginaAtual - 1)} aria-label="Página anterior"><Icone nome="voltar" /></button><span>{paginaAtual} <span className="muted">de {totalPaginas}</span></span><button className="botao-pagina" disabled={paginaAtual >= totalPaginas} onClick={() => setPagina(paginaAtual + 1)} aria-label="Próxima página"><Icone nome="seta" /></button></div></div>
              </>}
            </section>
            <footer className="rodape-lista"><p>Coletas em dia: realizadas há até {LIMITE_DIAS_COLETA} dias. A situação do inventário não indica se o computador está ligado.</p>{dadosAD && <p>Consulta ao AD: {formatarData(dadosAD.dataConsulta)}</p>}</footer>
          </> : <>
            <button className="botao-voltar" onClick={voltar}><Icone nome="voltar" />Voltar aos computadores</button>
            <header className="cabecalho cabecalho-dispositivo"><div className="titulo-dispositivo"><span className="icone-detalhe"><Icone nome="computador" /></span><div><span className="subtitulo">DETALHES DO DISPOSITIVO</span><h1>{apelidoDe(inventario.computador.nome) || inventario.computador.nome}</h1><p>{inventario.sistema.nome} · {inventario.computador.dominio || 'Domínio não informado'}</p></div></div>{podeEditarApelidos && <button className="botao-secundario" disabled={!apelidosCarregados || Boolean(erroApelidos)} onClick={() => abrirApelido(inventario.computador.nome)}>Editar apelido</button>}</header>
            <p className="nome-real-detalhe">Nome real: <strong>{inventario.computador.nome}</strong></p>
            <ResumoHardware dados={inventario} data={formatarData(inventario.coletadoEm)} />
            <AtualizacaoDispositivo key={inventario.computador.nome} nome={inventario.computador.nome} onConcluido={atualizarInventarioConcluido} />
            <div className="abas-detalhe" role="tablist" aria-label="Informações do dispositivo" onKeyDown={navegarAbas}><button id="aba-hardware" role="tab" tabIndex={abaDetalhe === 'hardware' ? 0 : -1} aria-selected={abaDetalhe === 'hardware'} aria-controls="conteudo-hardware" onClick={() => setAbaDetalhe('hardware')}><Icone nome="chip" />Especificações</button><button id="aba-alteracoes" role="tab" tabIndex={abaDetalhe === 'alteracoes' ? 0 : -1} aria-selected={abaDetalhe === 'alteracoes'} aria-controls="conteudo-alteracoes" onClick={() => setAbaDetalhe('alteracoes')}><Icone nome="relogio" />Alterações entre coletas</button></div>
            {abaDetalhe === 'alteracoes' ? <div id="conteudo-alteracoes" role="tabpanel" aria-labelledby="aba-alteracoes"><Comparacao key={`${inventario.computador.nome}-${revisaoComparacao}`} nome={inventario.computador.nome} /></div> : <div id="conteudo-hardware" role="tabpanel" aria-labelledby="aba-hardware">
              <Especificacoes key={inventario.computador.nome} dados={inventario} />
            </div>}
          </>}
        </main>
      </div>
      {editandoApelido && <EditorApelido key={editandoApelido} nome={editandoApelido} registro={apelidos[editandoApelido.toUpperCase()]} onSalvar={salvarApelido} onFechar={() => setEditandoApelido(null)} onConflito={() => setRevisaoApelidos(v => v + 1)} />}
    </div>
  )
}

export default App
