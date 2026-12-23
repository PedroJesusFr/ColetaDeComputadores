import { useCallback, useEffect, useRef, useState } from 'react'
import Icone from './Icone'
import { apiLocal } from './apiLocal'
import { useAutenticacao } from './authContexto'

interface Solicitacao {
  id: string
  estado: 'pendente' | 'em_execucao' | 'concluido' | 'falhou'
  criado_em: string
  finalizado_em: string | null
  erro: string | null
}

interface Acompanhamento {
  solicitacao: Solicitacao | null
  agente: { ativo: boolean; conectado: boolean; suporta_solicitacoes: boolean; espera_continua: boolean; ultimo_contato: string | null }
}

const rotulos = {
  pendente: 'Aguardando o agente', em_execucao: 'Coletando inventário',
  concluido: 'Atualização concluída', falhou: 'Falha na atualização',
}

function data(valor: string) {
  return new Date(valor).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })
}

export default function AtualizacaoDispositivo({ nome, onConcluido }: {
  nome: string; onConcluido: (nome: string) => Promise<void>
}) {
  const [dados, setDados] = useState<Acompanhamento | null>(null)
  const [erro, setErro] = useState('')
  const [enviando, setEnviando] = useState(false)
  const { usuario } = useAutenticacao()
  const podeColetar = usuario.permissoes.includes('coletar')
  const ultimoConcluido = useRef('')
  const consultando = useRef(false)

  const api = useCallback((caminho: string, metodo = 'GET', signal?: AbortSignal) =>
    apiLocal<Acompanhamento | Solicitacao>(caminho, metodo, undefined, signal), [])

  useEffect(() => {
    const controller = new AbortController()
    async function consultar() {
      if (consultando.current) return
      consultando.current = true
      try {
        const estado = await api(`/api/computadores/${encodeURIComponent(nome)}/atualizacao`, 'GET', controller.signal) as Acompanhamento
        if (controller.signal.aborted) return
        setDados(estado)
        if (estado.solicitacao?.estado === 'concluido' && ultimoConcluido.current !== estado.solicitacao.id) {
          await onConcluido(nome)
          ultimoConcluido.current = estado.solicitacao.id
        }
        if (!controller.signal.aborted) setErro('')
      } catch (falha) {
        if (!controller.signal.aborted) setErro(falha instanceof Error ? falha.message : 'Falha ao consultar atualização.')
      } finally { consultando.current = false }
    }
    void consultar()
    const intervalo = window.setInterval(() => void consultar(), 3000)
    return () => { controller.abort(); window.clearInterval(intervalo) }
  }, [nome, api, onConcluido])

  async function solicitar() {
    setEnviando(true)
    setErro('')
    try {
      const solicitacao = await api(`/api/computadores/${encodeURIComponent(nome)}/atualizacao`, 'POST') as Solicitacao
      setDados(anterior => anterior ? { ...anterior, solicitacao } : anterior)
    } catch (falha) {
      setErro(falha instanceof Error ? falha.message : 'Não foi possível solicitar a coleta.')
    } finally { setEnviando(false) }
  }

  const ativa = dados?.solicitacao?.estado === 'pendente' || dados?.solicitacao?.estado === 'em_execucao'
  return <section className="painel atualizacao-dispositivo" aria-label="Atualização do dispositivo">
    <div className="atualizacao-cabecalho">
      <div><h2>Coleta do dispositivo</h2><p>Solicite uma nova leitura das especificações deste computador.</p></div>
      <button className="botao-acao" disabled={!podeColetar || !dados?.agente.ativo || ativa || enviando} onClick={() => void solicitar()}>
        <Icone nome="atualizar" className={ativa || enviando ? 'girando' : ''} />{enviando ? 'Solicitando...' : ativa ? 'Atualização em andamento' : 'Atualizar dispositivo'}
      </button>
    </div>
    <div aria-live="polite">
      {!podeColetar && <p>Seu perfil permite consultar o inventário, mas não solicitar novas coletas.</p>}
      {erro && <p className="erro" role="alert">{erro}</p>}
      {!dados && !erro && <p>Consultando agente...</p>}
      {dados && <>
        {!dados.agente.ativo ? <p>Este computador não possui agente com credencial ativa.</p>
          : !dados.agente.suporta_solicitacoes ? <p className="aviso-agente">O agente ainda não confirmou suporte à coleta pelo dashboard. Verifique a atualização e a conexão; o pedido fica aguardando.</p>
          : <p>{dados.agente.conectado ? 'Agente com contato recente.' : 'Agente sem contato recente. Pedidos aguardam a reconexão.'} {dados.agente.espera_continua ? 'O agente aguarda os pedidos em segundo plano.' : 'Versão anterior: consulta os pedidos a cada minuto.'}</p>}
        {dados.solicitacao && <div className={`estado-atualizacao estado-${dados.solicitacao.estado}`}>
          <strong>{rotulos[dados.solicitacao.estado]}</strong>
          <span>Solicitada em {data(dados.solicitacao.criado_em)}</span>
          {dados.solicitacao.finalizado_em && <span>Finalizada em {data(dados.solicitacao.finalizado_em)}</span>}
          {dados.solicitacao.erro && <p className="erro">{dados.solicitacao.erro}</p>}
          {dados.solicitacao.estado === 'pendente' && <p>O computador precisa estar ligado e ter acesso ao servidor. A coleta semanal continua independente.</p>}
        </div>}
      </>}
    </div>
  </section>
}
