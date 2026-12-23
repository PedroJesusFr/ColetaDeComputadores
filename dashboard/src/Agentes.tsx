import { useEffect, useState } from 'react'
import { apiLocal } from './apiLocal'
import Icone from './Icone'
import Instaladores from './Instaladores'

interface Versao { versao: number; sha256: string; tamanho: number; criado_em: string }
interface Agente {
  computador: string; ativo: boolean; versao: number | null; conectado: boolean
  atualizacao: { id: string; versao: number; estado: string; criado_em: string; finalizado_em: string | null; erro: string | null } | null
}
interface Resumo { versoes: Versao[]; agentes: Agente[] }
const estados: Record<string, string> = { pendente: 'Aguardando conexão', em_execucao: 'Instalando e verificando', concluido: 'Atualização confirmada', falhou: 'Falha na atualização' }

export default function Agentes({ apelidos = {} }: { apelidos?: Record<string, string> }) {
  const [dados, setDados] = useState<Resumo | null>(null)
  const [selecionada, setSelecionada] = useState(0)
  const [erro, setErro] = useState('')
  const [mensagem, setMensagem] = useState('')
  const [ocupado, setOcupado] = useState('')
  const [revisao, setRevisao] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let carregando = false
    async function carregar() {
      if (carregando) return
      carregando = true
      try {
        const resumo = await apiLocal<Resumo>('/api/gerenciamento/agentes/versoes', 'GET', undefined, controller.signal)
        if (!controller.signal.aborted) setDados(resumo)
      } catch (falha) {
        if (!controller.signal.aborted) setErro(falha instanceof Error ? falha.message : 'Não foi possível consultar os agentes.')
      } finally { carregando = false }
    }
    void carregar()
    const timer = window.setInterval(() => void carregar(), 5000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [revisao])

  const alvo = dados?.versoes.find(v => v.versao === selecionada) ?? dados?.versoes[0]

  async function publicar() {
    setOcupado('publicar'); setErro(''); setMensagem('')
    try {
      const versao = await apiLocal<Versao>('/api/gerenciamento/agentes/publicar', 'POST')
      setSelecionada(versao.versao)
      setMensagem(`Versão v${versao.versao} disponível. Escolha abaixo em qual computador enviá-la.`)
      setRevisao(v => v + 1)
    } catch (falha) { setErro(falha instanceof Error ? falha.message : 'Falha ao publicar a versão.') }
    finally { setOcupado('') }
  }

  async function enviar(nome: string) {
    if (!alvo) return
    setOcupado(nome); setErro(''); setMensagem('')
    try {
      await apiLocal(`/api/computadores/${encodeURIComponent(nome)}/atualizacao-agente`, 'POST', { versao: alvo.versao })
      setMensagem(`Atualização para v${alvo.versao} solicitada para ${nome}. Acompanhe o resultado na tabela.`)
      setRevisao(v => v + 1)
    } catch (falha) { setErro(falha instanceof Error ? falha.message : 'Não foi possível enviar a atualização.') }
    finally { setOcupado('') }
  }

  return <>
    <header className="cabecalho cabecalho-lista"><div><span className="subtitulo">DISTRIBUIÇÃO PELA REDE</span><h1>Agentes</h1><p>Publique uma versão do coletor e acompanhe a instalação em cada computador.</p></div>
      <button className="botao-acao" disabled={Boolean(ocupado)} onClick={() => void publicar()}><Icone nome="atualizar" />{ocupado === 'publicar' ? 'Publicando...' : 'Publicar versão atual'}</button>
    </header>
    <Instaladores />
    <p className="aviso-limpeza">Primeira ativação: use o instalador único acima. Agentes v1, v2 e v3 ainda precisam receber a base v4 uma vez. Atualizações futuras chegam pela conexão do próprio agente, sem abrir portas no cliente.</p>
    {erro && <p className="erro" role="alert">{erro} <button className="link-texto" onClick={() => { setErro(''); setRevisao(v => v + 1) }}>Consultar novamente</button></p>}
    {mensagem && <p className="comparacao-sem-alteracoes" role="status">{mensagem}</p>}
    <section className="painel painel-versao"><h2>Versão para distribuição</h2><p>Publicar cria um pacote dos arquivos atuais do coletor no servidor. Isso não atualiza nenhum computador automaticamente. Código idêntico reutiliza a versão existente.</p>
      {dados?.versoes.length ? <><label htmlFor="versao-distribuicao">Versão publicada</label><select id="versao-distribuicao" value={alvo?.versao} disabled={Boolean(ocupado)} onChange={e => setSelecionada(Number(e.target.value))}>{dados.versoes.map(v => <option key={v.versao} value={v.versao}>v{v.versao} — {new Date(v.criado_em).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })}</option>)}</select><p className="hash-pacote">SHA-256: {alvo?.sha256}</p></> : <p>{dados ? 'Nenhuma versão publicada. Use o botão acima para preparar a primeira.' : 'Consultando versões...'}</p>}
    </section>
    <section className="painel painel-listagem"><div className="painel-header"><div><h2>Computadores com agente</h2><p>Credenciais e inventários pendentes são preservados. Se a nova versão não confirmar funcionamento, o agente restaura o código anterior.</p></div></div>
      {!dados ? <div className="carregamento">Consultando agentes...</div> : dados.agentes.length === 0 ? <div className="vazio">Nenhum agente cadastrado.</div> : <div className="tabela-wrapper"><table><thead><tr><th scope="col">Computador</th><th scope="col">Código instalado</th><th scope="col">Contato</th><th scope="col">Último pedido</th><th scope="col">Ação</th></tr></thead><tbody>{dados.agentes.map(agente => {
        const ativa = ['pendente', 'em_execucao'].includes(agente.atualizacao?.estado ?? '')
        const disponivel = Boolean(alvo && agente.ativo && agente.versao !== null && agente.versao < alvo.versao && !ativa)
        return <tr key={agente.computador}><td><div className="nome-exibicao"><strong>{apelidos[agente.computador] || agente.computador}</strong>{apelidos[agente.computador] && <small>{agente.computador}</small>}</div></td><td>{agente.versao === null ? 'Base v4 necessária' : `v${agente.versao}`}</td><td><span className={agente.conectado ? 'status' : 'status-indefinido'}>{!agente.ativo ? 'Revogado' : agente.conectado ? 'Contato recente' : 'Sem contato recente'}</span></td><td>{agente.atualizacao ? <div className="status-software"><span className={agente.atualizacao.estado === 'falhou' ? 'status-atrasado' : agente.atualizacao.estado === 'concluido' ? 'status' : 'status-pendente'}>v{agente.atualizacao.versao} · {estados[agente.atualizacao.estado]}</span>{agente.atualizacao.erro && <small>{agente.atualizacao.erro}</small>}</div> : 'Sem pedidos'}</td><td><button className="botao-secundario" disabled={!disponivel || Boolean(ocupado)} onClick={() => void enviar(agente.computador)}>{ocupado === agente.computador ? 'Enviando...' : ativa ? 'Em andamento' : agente.versao === null ? 'Instalar base v4' : alvo && agente.versao >= alvo.versao ? 'Em dia' : alvo ? `Enviar v${alvo.versao}` : 'Sem versão'}</button></td></tr>
      })}</tbody></table></div>}
    </section>
  </>
}
