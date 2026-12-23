import { Fragment, useEffect, useRef, useState, type FormEvent } from 'react'
import { apiLocal, ErroApiLocal } from './apiLocal'
import Icone from './Icone'
import { useAutenticacao } from './authContexto'

interface Registro {
  id: number
  computador: string
  data_limpeza: string
  observacao: string
  registrado_em: string
}

function data(valor: string) {
  return valor.split('-').reverse().join('/')
}

function instante(valor: string) {
  return new Date(valor).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'short' })
}

export default function Limpezas({ computadores, carregandoComputadores, avisoComputadores, apelidos = {} }: {
  computadores: string[]; carregandoComputadores: boolean; avisoComputadores: boolean; apelidos?: Record<string, string>
}) {
  const { usuario } = useAutenticacao()
  const podeEditar = usuario.permissoes.includes('editar_limpeza')
  const [registros, setRegistros] = useState<Registro[]>([])
  const [hoje, setHoje] = useState('')
  const [carregando, setCarregando] = useState(true)
  const [erro, setErro] = useState('')
  const [sucesso, setSucesso] = useState('')
  const [busca, setBusca] = useState('')
  const [filtro, setFiltro] = useState('todos')
  const [pagina, setPagina] = useState(1)
  const [editando, setEditando] = useState<string | null>(null)
  const [dataLimpeza, setDataLimpeza] = useState('')
  const [observacao, setObservacao] = useState('')
  const [versao, setVersao] = useState(0)
  const [salvando, setSalvando] = useState(false)
  const [historico, setHistorico] = useState<Registro[]>([])
  const [erroHistorico, setErroHistorico] = useState('')
  const [carregandoHistorico, setCarregandoHistorico] = useState(false)
  const campoData = useRef<HTMLInputElement>(null)

  async function carregar(signal?: AbortSignal) {
    try {
      const dados = await apiLocal<{ registros: Registro[]; hoje: string }>('/api/limpezas', 'GET', undefined, signal)
      if (!signal?.aborted) { setRegistros(dados.registros); setHoje(dados.hoje); setErro('') }
    } catch (falha) {
      if (!signal?.aborted) setErro(falha instanceof Error ? falha.message : 'Não foi possível consultar as limpezas.')
    } finally { if (!signal?.aborted) setCarregando(false) }
  }

  useEffect(() => {
    const controller = new AbortController()
    apiLocal<{ registros: Registro[]; hoje: string }>('/api/limpezas', 'GET', undefined, controller.signal)
      .then(dados => { if (!controller.signal.aborted) { setRegistros(dados.registros); setHoje(dados.hoje); setErro('') } })
      .catch(falha => { if (!controller.signal.aborted) setErro(falha instanceof Error ? falha.message : 'Não foi possível consultar as limpezas.') })
      .finally(() => { if (!controller.signal.aborted) setCarregando(false) })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!editando) return
    campoData.current?.focus()
    const controller = new AbortController()
    apiLocal<{ historico: Registro[] }>(`/api/computadores/${encodeURIComponent(editando)}/limpezas`, 'GET', undefined, controller.signal)
      .then(dados => { if (!controller.signal.aborted) setHistorico(dados.historico) })
      .catch(() => { if (!controller.signal.aborted) setErroHistorico('Não foi possível consultar o histórico. Feche e abra o registro para tentar novamente.') })
      .finally(() => { if (!controller.signal.aborted) setCarregandoHistorico(false) })
    return () => controller.abort()
  }, [editando])

  const porNome = new Map(registros.map(registro => [registro.computador, registro]))
  const nomes = [...new Set([...computadores.map(nome => nome.toUpperCase()), ...porNome.keys()])].sort((a, b) => a.localeCompare(b, 'pt-BR'))
  const filtrados = nomes.filter(nome => (nome.toLowerCase().includes(busca.trim().toLowerCase()) || (apelidos[nome] ?? '').toLowerCase().includes(busca.trim().toLowerCase())) &&
    (filtro === 'todos' || (filtro === 'registrados' ? porNome.has(nome) : !porNome.has(nome))))
  const totalPaginas = Math.max(1, Math.ceil(filtrados.length / 12))
  const paginaAtual = Math.min(pagina, totalPaginas)
  const inicio = (paginaAtual - 1) * 12
  const ocupado = carregando || carregandoComputadores

  function editar(nome: string) {
    const registro = porNome.get(nome)
    setDataLimpeza(registro?.data_limpeza ?? '')
    setObservacao(registro?.observacao ?? '')
    setVersao(registro?.id ?? 0)
    setHistorico([])
    setErroHistorico('')
    setCarregandoHistorico(true)
    setSucesso('')
    setErro('')
    setEditando(nome)
  }

  async function salvar(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editando || salvando) return
    setSalvando(true)
    setErro('')
    try {
      const registro = await apiLocal<Registro>(`/api/computadores/${encodeURIComponent(editando)}/limpezas`, 'POST', {
        data_limpeza: dataLimpeza, observacao, versao,
      })
      setRegistros(anteriores => [...anteriores.filter(item => item.computador !== registro.computador), registro])
      setSucesso(`Data de limpeza de ${registro.computador} salva: ${data(registro.data_limpeza)}.`)
      setEditando(null)
    } catch (falha) {
      const mensagem = falha instanceof Error ? falha.message : 'Não foi possível salvar a data.'
      if (falha instanceof ErroApiLocal && falha.status === 409) {
        setCarregando(true)
        await carregar()
        setEditando(null)
      }
      setErro(mensagem)
    } finally { setSalvando(false) }
  }

  return <>
    <header className="cabecalho cabecalho-lista"><div><span className="subtitulo">MANUTENÇÃO</span><h1>Última limpeza</h1><p>Registre e consulte a data de limpeza dos computadores.</p></div>
      <button className="botao-secundario" disabled={ocupado || salvando} onClick={() => { setCarregando(true); setEditando(null); setSucesso(''); void carregar() }}><Icone nome="atualizar" className={carregando ? 'girando' : ''} />Atualizar registros</button>
    </header>
    <div className="resumo-limpezas"><span><strong>{ocupado ? '—' : porNome.size}</strong> com data registrada</span><span><strong>{ocupado ? '—' : nomes.length - porNome.size}</strong> sem registro de limpeza</span><p>Informação preenchida manualmente no dashboard. A coleta de hardware não altera essas datas.</p></div>
    {avisoComputadores && <p className="aviso-limpeza" role="status">A lista de computadores está parcialmente indisponível. Os registros de limpeza existentes continuam disponíveis.</p>}
    {erro && <p className="erro" role="alert">{erro}</p>}{sucesso && <p className="comparacao-sem-alteracoes" role="status">{sucesso}</p>}
    <section className="painel painel-listagem" aria-labelledby="titulo-limpezas">
      <div className="painel-header"><div><h2 id="titulo-limpezas">Limpeza dos computadores <span className="contagem">{filtrados.length}</span></h2><p>Altere a data quando uma limpeza for realizada ou corrija um registro anterior.</p></div></div>
      <div className="barra-filtros"><div className="campo-busca"><label htmlFor="busca-limpeza">Pesquisar computador</label><div className="input-icone"><Icone nome="busca" /><input id="busca-limpeza" type="search" value={busca} placeholder="Nome do computador..." disabled={salvando} onChange={e => { setBusca(e.target.value); setPagina(1); setEditando(null) }} /></div></div>
        <div className="campo-filtro"><label htmlFor="filtro-limpeza">Registro de limpeza</label><select id="filtro-limpeza" value={filtro} disabled={salvando} onChange={e => { setFiltro(e.target.value); setPagina(1); setEditando(null) }}><option value="todos">Todos os computadores</option><option value="registrados">Com data registrada</option><option value="sem-registro">Sem registro</option></select></div>
      </div>
      {ocupado ? <div className="carregamento" role="status">Carregando registros de limpeza...</div> : filtrados.length === 0 ? <div className="vazio"><Icone nome="busca" /><h3>Nenhum computador encontrado</h3><p>Verifique a pesquisa ou o filtro selecionado.</p></div> : <>
        <div className="tabela-wrapper"><table><caption className="sr-only">Datas de limpeza registradas manualmente</caption><thead><tr><th scope="col">Computador</th><th scope="col">Última limpeza</th><th scope="col">Observação</th><th scope="col">Ação</th></tr></thead><tbody>
          {filtrados.slice(inicio, inicio + 12).map(nome => { const registro = porNome.get(nome); return <Fragment key={nome}>
            <tr><td><div className="dispositivo-celula"><span className="dispositivo-icone"><Icone nome="computador" /></span><div className="nome-exibicao"><strong>{apelidos[nome] || nome}</strong>{apelidos[nome] && <small>{nome}</small>}</div></div></td><td>{registro ? <span className="data-limpeza">{data(registro.data_limpeza)}</span> : <span className="status-indefinido">Não registrada</span>}</td><td className="observacao-limpeza">{registro?.observacao || '—'}</td><td><button className="botao-detalhes" disabled={!podeEditar || salvando || editando === nome || !hoje} aria-expanded={editando === nome} aria-controls={editando === nome ? 'editor-limpeza' : undefined} onClick={() => editar(nome)}>{registro ? 'Editar data' : 'Registrar limpeza'}<Icone nome="seta" /></button></td></tr>
            {editando === nome && <tr><td colSpan={4} className="editor-limpeza" id="editor-limpeza"><form onSubmit={e => void salvar(e)}>
              <h3>Limpeza de {nome}</h3><div className="campos-limpeza"><div><label htmlFor="data-limpeza">Data da última limpeza</label><input ref={campoData} id="data-limpeza" type="date" required max={hoje} value={dataLimpeza} disabled={salvando} onChange={e => setDataLimpeza(e.target.value)} /></div><div><label htmlFor="observacao-limpeza">Observação <span>(opcional)</span></label><input id="observacao-limpeza" maxLength={300} value={observacao} disabled={salvando} placeholder="Ex.: limpeza interna e dos filtros" onChange={e => setObservacao(e.target.value)} /></div></div>
              <p className="nota-limpeza">Informe a data em que a limpeza foi feita. Uma correção preserva os registros anteriores.</p>
              <div className="acoes-limpeza"><button type="submit" className="botao-acao" disabled={salvando || !dataLimpeza}>{salvando ? 'Salvando...' : 'Salvar data'}</button><button type="button" className="botao-secundario" disabled={salvando} onClick={() => setEditando(null)}>Cancelar</button></div>
            </form><details className="historico-limpeza"><summary>Histórico de registros</summary>{carregandoHistorico ? <p>Carregando histórico...</p> : erroHistorico ? <p className="erro">{erroHistorico}</p> : historico.length === 0 ? <p>Nenhum registro anterior.</p> : <ol>{historico.map(item => <li key={item.id}><strong>Limpeza em {data(item.data_limpeza)}</strong><span>Registrada no dashboard em {instante(item.registrado_em)}</span>{item.observacao && <p>{item.observacao}</p>}</li>)}</ol>}</details></td></tr>}
          </Fragment> })}
        </tbody></table></div>
        <div className="paginacao"><span>{inicio + 1}–{Math.min(inicio + 12, filtrados.length)} de {filtrados.length} computadores</span><div><button className="botao-pagina" aria-label="Página anterior" disabled={paginaAtual <= 1 || salvando} onClick={() => { setPagina(paginaAtual - 1); setEditando(null) }}><Icone nome="voltar" /></button><span>{paginaAtual} de {totalPaginas}</span><button className="botao-pagina" aria-label="Próxima página" disabled={paginaAtual >= totalPaginas || salvando} onClick={() => { setPagina(paginaAtual + 1); setEditando(null) }}><Icone nome="seta" /></button></div></div>
      </>}
    </section>
  </>
}
