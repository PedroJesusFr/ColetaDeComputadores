import { useEffect, useRef, useState, type FormEvent } from 'react'
import { apiLocal, ErroApiLocal } from './apiLocal'

export interface Apelido { computador: string; apelido: string; versao: number; atualizado_em: string }

export default function EditorApelido({ nome, registro, onSalvar, onFechar, onConflito }: {
  nome: string; registro?: Apelido; onSalvar: (registro: Apelido) => void; onFechar: () => void; onConflito: () => void
}) {
  const dialogo = useRef<HTMLDialogElement>(null)
  const [valor, setValor] = useState(registro?.apelido ?? '')
  const [versao] = useState(registro?.versao ?? 0)
  const [salvando, setSalvando] = useState(false)
  const [erro, setErro] = useState('')
  useEffect(() => {
    const elemento = dialogo.current
    elemento?.showModal()
    return () => elemento?.close()
  }, [])

  async function salvar(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (salvando) return
    setSalvando(true); setErro('')
    try {
      const dados = await apiLocal<Apelido>(`/api/computadores/${encodeURIComponent(nome)}/apelido`, 'POST', {
        apelido: valor, versao,
      })
      onSalvar(dados)
    } catch (falha) {
      setErro(falha instanceof Error ? falha.message : 'Não foi possível salvar o apelido.')
      if (falha instanceof ErroApiLocal && falha.status === 409) onConflito()
    } finally { setSalvando(false) }
  }

  return <dialog ref={dialogo} className="dialogo-apelido" aria-labelledby="titulo-apelido" aria-describedby="nota-apelido"
    onCancel={e => { e.preventDefault(); if (!salvando) onFechar() }}>
    <form onSubmit={e => void salvar(e)}><span className="subtitulo">NOME NO DASHBOARD</span><h2 id="titulo-apelido">Apelido do computador</h2>
      <p className="identidade-apelido">Nome real: <strong>{nome}</strong></p>
      <label htmlFor="valor-apelido">Apelido</label><input id="valor-apelido" type="text" maxLength={80} value={valor} disabled={salvando}
        placeholder="Ex.: Recepção — Ana" autoComplete="off" onChange={e => setValor(e.target.value)} />
      <p id="nota-apelido">Só muda a exibição no dashboard. O nome do Windows e da rede continua igual. Deixe vazio para remover o apelido.</p>
      {erro && <p className="erro" role="alert">{erro}</p>}
      <div className="acoes-limpeza"><button className="botao-acao" type="submit" disabled={salvando}>{salvando ? 'Salvando...' : 'Salvar apelido'}</button>
        <button className="botao-secundario" type="button" disabled={salvando} onClick={onFechar}>Cancelar</button></div>
    </form>
  </dialog>
}
