let csrf = ''
let sessaoPendente: Promise<string> | null = null
let geracao = 0

export function definirCsrf(valor: string) { csrf = valor; geracao++; sessaoPendente = null }
export function expirarSessao() { definirCsrf(''); window.dispatchEvent(new Event('lano:sessao-expirada')) }

export class ErroApiLocal extends Error {
  status: number
  constructor(mensagem: string, status: number) {
    super(mensagem)
    this.status = status
  }
}

async function abrirSessao() {
  if (csrf) return csrf
  if (!sessaoPendente) {
    const inicio = geracao
    sessaoPendente = (async () => {
      const resposta = await fetch('/api/gerenciamento/sessao', { headers: { 'X-Inventory-UI': '1' } })
      if (!resposta.ok) {
        if (resposta.status === 401 && inicio === geracao) expirarSessao()
        throw new ErroApiLocal('Entre com sua conta para continuar.', resposta.status)
      }
      const dados = await resposta.json() as { csrf: string }
      if (inicio === geracao) csrf = dados.csrf
      return csrf
    })().finally(() => { if (inicio === geracao) sessaoPendente = null })
  }
  return sessaoPendente
}

export async function apiLocal<T>(caminho: string, metodo = 'GET', dados?: unknown, signal?: AbortSignal): Promise<T> {
  for (let tentativa = 0; tentativa < 2; tentativa++) {
    const token = await abrirSessao()
    const inicio = geracao
    const resposta = await fetch(caminho, { method: metodo, signal,
      headers: { 'X-Inventory-UI': '1', 'X-CSRF-Token': token, ...(dados === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: dados === undefined ? undefined : JSON.stringify(dados),
    })
    if (resposta.status === 403 && resposta.headers.get('X-Auth-Reason') === 'csrf' && tentativa === 0) { csrf = ''; continue }
    if (resposta.status === 401 && inicio === geracao && !signal?.aborted) expirarSessao()
    if (!resposta.ok) {
      const falha = await resposta.json() as { detail?: unknown }
      throw new ErroApiLocal(typeof falha.detail === 'string' ? falha.detail : 'Confira os dados e tente novamente.', resposta.status)
    }
    return await resposta.json() as T
  }
  throw new Error('Sessão local indisponível.')
}
