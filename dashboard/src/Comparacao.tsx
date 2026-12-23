import { useEffect, useState } from 'react'
import { apiLocal } from './apiLocal'

type Valor = string | number | boolean | null | Valor[] | { [campo: string]: Valor }

interface Alteracao {
  componente: string
  tipo?: 'configuracao' | 'periferico_usb'
  antes: Valor
  depois: Valor
}

interface Resultado {
  comparavel: boolean
  coleta_anterior?: { id: number; data: string | null }
  coleta_atual?: { id: number; data: string | null }
  houve_alteracoes?: boolean
  alteracoes: Alteracao[]
}

const nomes: Record<string, string> = {
  nome: 'Nome', versao: 'Versão', arquitetura: 'Arquitetura',
  fabricante: 'Fabricante', modelo: 'Modelo', nucleos: 'Núcleos',
  threads: 'Threads', totalGB: 'Total (GB)', modulos: 'Módulos',
  capacidadeGB: 'Capacidade (GB)', velocidadeMHz: 'Velocidade (MHz)',
  tipoSMBIOS: 'Tipo SMBIOS', tamanhoGB: 'Capacidade (GB)',
  interface: 'Interface', serial: 'Serial',
}

function ValorComparado({ valor }: { valor: Valor }) {
  if (valor === null) return <span>Não informado</span>
  if (Array.isArray(valor)) {
    if (!valor.length) return <span>Nenhum componente</span>
    return <ol className="componentes-comparados">{valor.map((item, index) => (
      <li key={index}><ValorComparado valor={item} /></li>
    ))}</ol>
  }
  if (typeof valor === 'object') {
    return <dl className="valores-comparados">{Object.entries(valor).map(([campo, item]) => (
      <div key={campo}><dt>{nomes[campo] ?? campo}</dt><dd><ValorComparado valor={item} /></dd></div>
    ))}</dl>
  }
  return <span>{String(valor)}</span>
}

function dataColeta(data: string | null) {
  if (!data) return 'Data não informada'
  const date = new Date(data)
  return Number.isNaN(date.getTime()) ? 'Data inválida' : date.toLocaleString('pt-BR', {
    timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'short',
  })
}

export default function Comparacao({ nome }: { nome: string }) {
  const [resultado, setResultado] = useState<Resultado | null>(null)
  const [erro, setErro] = useState('')
  const [tentativa, setTentativa] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    async function carregar() {
      try {
        const dados = await apiLocal<Resultado>(`/api/computadores/${encodeURIComponent(nome)}/comparar`, 'GET', undefined, controller.signal)
        if (!controller.signal.aborted) setResultado(dados)
      } catch {
        if (!controller.signal.aborted) setErro('Não foi possível consultar a comparação de coletas.')
      }
    }
    void carregar()
    return () => controller.abort()
  }, [nome, tentativa])

  return (
    <section className="painel painel-comparacao" aria-labelledby="titulo-comparacao">
      <h2 id="titulo-comparacao">Alterações entre coletas</h2>
      <p className="descricao-comparacao">Comparação das duas últimas coletas recebidas.</p>
      <div aria-live="polite">
        {erro ? <>
          <p className="erro" role="alert">{erro}</p>
          <button className="botao-acao" onClick={() => {
            setResultado(null)
            setErro('')
            setTentativa(valor => valor + 1)
          }}>Tentar novamente</button>
        </> : !resultado ? <p>Carregando comparação...</p>
          : !resultado.comparavel ? <p>São necessárias duas coletas para comparar este dispositivo.</p>
          : <>
            <p className="descricao-comparacao">
              Anterior: {dataColeta(resultado.coleta_anterior?.data ?? null)}
              {' · '}Atual: {dataColeta(resultado.coleta_atual?.data ?? null)}
            </p>
            {!resultado.houve_alteracoes ? <p className="comparacao-sem-alteracoes">Nenhuma alteração de hardware ou sistema operacional entre as duas coletas.</p>
              : resultado.alteracoes.map(alteracao => (
                <article className="alteracao-componente" key={alteracao.componente}>
                  <h3>{({ 'Memoria RAM': 'Memória RAM', 'Placa-mae': 'Placa-mãe' } as Record<string, string>)[alteracao.componente] ?? alteracao.componente}</h3>
                  {(alteracao.tipo === 'periferico_usb' || alteracao.componente === 'Discos USB externos') && (
                    <p className="aviso-usb">Mudança em dispositivo USB externo. Pode representar conexão ou desconexão temporária; não confirma troca permanente de hardware.</p>
                  )}
                  <div className="comparacao-colunas">
                    <div><h4>Antes</h4><ValorComparado valor={alteracao.antes} /></div>
                    <div><h4>Depois</h4><ValorComparado valor={alteracao.depois} /></div>
                  </div>
                </article>
              ))}
          </>}
      </div>
    </section>
  )
}
