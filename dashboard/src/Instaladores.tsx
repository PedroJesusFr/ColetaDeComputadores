import { useEffect, useState } from 'react'
import { apiLocal } from './apiLocal'

interface Lote { id: string; titulo: string; limite: number; usados: number; expira_em: number; revogado: number }
const comando = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\instalar.ps1'

export default function Instaladores() {
  const [lotes, setLotes] = useState<Lote[]>([])
  const [titulo, setTitulo] = useState('Instalação de computadores')
  const [limite, setLimite] = useState(50)
  const [horas, setHoras] = useState(8)
  const [agora, setAgora] = useState(() => Date.now())
  const [erro, setErro] = useState('')
  const [mensagem, setMensagem] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [revisao, setRevisao] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    async function consultar() {
      try {
        const dados = await apiLocal<{ lotes: Lote[] }>('/api/gerenciamento/instaladores', 'GET', undefined, controller.signal)
        if (!controller.signal.aborted) { setLotes(dados.lotes); setAgora(Date.now()) }
      } catch (falha) { if (!controller.signal.aborted) setErro(falha instanceof Error ? falha.message : 'Falha ao consultar instaladores.') }
    }
    void consultar()
    const timer = window.setInterval(() => void consultar(), 10000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [revisao])

  async function executar(acao: () => Promise<void>) {
    setOcupado(true); setErro(''); setMensagem('')
    try { await acao(); setRevisao(v => v + 1) }
    catch (falha) { setErro(falha instanceof Error ? falha.message : 'Não foi possível concluir a operação.') }
    finally { setOcupado(false) }
  }
  async function baixar(id: string) {
    const pacote = await apiLocal<{ nome: string; conteudo: string }>(`/api/gerenciamento/instaladores/${id}/pacote`)
    const bytes = Uint8Array.from(atob(pacote.conteudo), c => c.charCodeAt(0))
    const url = URL.createObjectURL(new Blob([bytes], { type: 'application/zip' }))
    const link = document.createElement('a')
    link.href = url; link.download = `Lanobrasil-Instalador-${id.slice(0, 8)}.zip`; link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    setMensagem('ZIP preparado. Extraia inteiro em cada PC e execute o comando abaixo como administrador.')
  }

  return <section className="painel painel-versao instaladores">
    <h2>Instalador único para vários PCs</h2>
    <p>Gere um ZIP, copie o mesmo arquivo para os computadores e extraia inteiro. O instalador identifica cada PC e cria uma credencial individual, inclusive com conta local e em notebooks conectados à LAN ou VPN.</p>
    <form className="formulario-instalador" onSubmit={e => { e.preventDefault(); void executar(async () => {
      await apiLocal<Lote>('/api/gerenciamento/instaladores', 'POST', { titulo, limite, horas })
      setMensagem('Lote criado. Use Baixar ZIP na lista abaixo.')
    }) }}>
      <label>Identificação do lote<input value={titulo} onChange={e => setTitulo(e.target.value)} required maxLength={80} disabled={ocupado} /></label>
      <label>Máximo de novos PCs<input type="number" min={1} max={200} value={limite} onChange={e => setLimite(Number(e.target.value))} required disabled={ocupado} /></label>
      <label>Validade em horas<input type="number" min={1} max={24} value={horas} onChange={e => setHoras(Number(e.target.value))} required disabled={ocupado} /></label>
      <button className="botao-acao" disabled={ocupado} type="submit">{ocupado ? 'Aguarde...' : 'Gerar instalador'}</button>
    </form>
    <p>Na pasta extraída, abra o PowerShell como administrador e rode:</p>
    <pre className="comando-instalacao"><code>{comando}</code></pre>
    <p className="aviso-limpeza">O ZIP autoriza novos cadastros durante o prazo do lote. Compartilhe somente com quem fará a instalação e revogue o lote ao terminar. Os agentes já instalados continuam funcionando.</p>
    {erro && <p className="erro" role="alert">{erro}</p>}
    {mensagem && <p className="comparacao-sem-alteracoes" role="status">{mensagem}</p>}
    {lotes.length > 0 && <div className="tabela-wrapper"><table><thead><tr><th>Lote</th><th>Novos PCs</th><th>Validade (Brasília)</th><th>Situação</th><th>Ações</th></tr></thead><tbody>{lotes.map(lote => {
      const expirado = lote.expira_em * 1000 <= agora
      const ativo = !lote.revogado && !expirado
      return <tr key={lote.id}><td><strong>{lote.titulo}</strong><small className="hash-pacote"> {lote.id.slice(0, 8)}</small></td><td>{lote.usados} / {lote.limite}</td><td>{new Date(lote.expira_em * 1000).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })}</td><td>{lote.revogado ? 'Revogado' : expirado ? 'Expirado' : lote.usados >= lote.limite ? 'Limite atingido' : 'Disponível'}</td><td><div className="acoes-instalador"><button className="botao-secundario" disabled={ocupado || !ativo} onClick={() => void executar(() => baixar(lote.id))}>Baixar ZIP</button><button className="link-texto" disabled={ocupado || !ativo} onClick={() => void executar(async () => {
        await apiLocal(`/api/gerenciamento/instaladores/${lote.id}/revogar`, 'POST')
        setMensagem('Lote revogado. Agentes já cadastrados foram preservados.')
      })}>Revogar lote</button></div></td></tr>
    })}</tbody></table></div>}
  </section>
}
