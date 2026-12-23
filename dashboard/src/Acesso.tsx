import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { apiLocal, definirCsrf, expirarSessao } from './apiLocal'
import { ContextoAutenticacao, type Usuario } from './authContexto'

interface Sessao { usuario: Usuario; csrf: string; expira_em: number }

export default function Acesso({ children }: { children: ReactNode }) {
  const [sessao, setSessao] = useState<Sessao | null>(null)
  const [verificando, setVerificando] = useState(true)
  const [usuario, setUsuario] = useState('')
  const [senha, setSenha] = useState('')
  const [erro, setErro] = useState('')
  const [enviando, setEnviando] = useState(false)
  const revisao = useRef(0)

  useEffect(() => {
    const controller = new AbortController()
    async function verificar() {
      const atual = revisao.current
      try {
        const resposta = await fetch('/api/gerenciamento/sessao', { headers: { 'X-Inventory-UI': '1' }, signal: controller.signal })
        if (resposta.ok) {
          const dados = await resposta.json() as Sessao
          if (!controller.signal.aborted && atual === revisao.current) { definirCsrf(dados.csrf); setSessao(dados); setErro('') }
        } else if (!controller.signal.aborted && atual === revisao.current) {
          definirCsrf(''); setSessao(null)
          if (resposta.status !== 401) setErro('Não foi possível verificar o acesso. Use o dashboard local do TI.')
        }
      } catch {
        if (!controller.signal.aborted && atual === revisao.current) setErro('O servidor está indisponível. Verifique se ele está ligado.')
      } finally { if (!controller.signal.aborted) setVerificando(false) }
    }
    function expirada() { revisao.current++; setSessao(null); setSenha(''); setErro('Sua sessão terminou. Entre novamente para continuar.') }
    void verificar()
    window.addEventListener('lano:sessao-expirada', expirada)
    window.addEventListener('focus', verificar)
    return () => { controller.abort(); window.removeEventListener('lano:sessao-expirada', expirada); window.removeEventListener('focus', verificar) }
  }, [])

  useEffect(() => {
    if (!sessao) return
    const timer = window.setTimeout(() => expirarSessao(), Math.max(0, sessao.expira_em * 1000 - Date.now()))
    return () => window.clearTimeout(timer)
  }, [sessao])

  async function entrar(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (enviando) return
    revisao.current++
    setEnviando(true); setErro('')
    try {
      const resposta = await fetch('/api/auth/entrar', { method: 'POST', headers: { 'X-Inventory-UI': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ usuario, senha }) })
      const dados = await resposta.json() as Sessao & { detail?: unknown }
      if (!resposta.ok) throw new Error(typeof dados.detail === 'string' ? dados.detail : 'Confira o usuário e a senha.')
      revisao.current++; definirCsrf(dados.csrf); setSenha(''); setSessao(dados)
    } catch (falha) { setErro(falha instanceof Error ? falha.message : 'Não foi possível entrar.'); setSenha('') }
    finally { setEnviando(false) }
  }

  async function sair() {
    revisao.current++
    try {
      await apiLocal('/api/auth/sair', 'POST')
      revisao.current++; definirCsrf(''); setSessao(null); setSenha(''); setErro('')
    } catch (falha) { setErro(falha instanceof Error ? falha.message : 'Não foi possível encerrar a sessão.') }
  }

  if (verificando) return <main className="tela-acesso"><div className="carregamento" role="status">Verificando acesso ao dashboard...</div></main>
  if (sessao) return <ContextoAutenticacao.Provider value={{ usuario: sessao.usuario, sair }}>
    {erro && <p className="erro erro-autenticacao" role="alert">{erro}</p>}{children}
  </ContextoAutenticacao.Provider>
  return <main className="tela-acesso"><section className="painel painel-acesso" aria-labelledby="titulo-acesso">
    <div className="marca marca-acesso"><strong>Inventário</strong></div>
    <span className="subtitulo">ACESSO AUTORIZADO</span><h1 id="titulo-acesso">Entre no dashboard</h1><p>Use sua conta para consultar o inventário e acessar as ações permitidas pelo seu perfil.</p>
    {erro && <p className="erro" role="alert">{erro}</p>}
    <form onSubmit={e => void entrar(e)}><label htmlFor="usuario-login">Usuário</label><input id="usuario-login" autoComplete="username" required minLength={2} maxLength={64} value={usuario} disabled={enviando} onChange={e => setUsuario(e.target.value)} />
      <label htmlFor="senha-login">Senha</label><input id="senha-login" type="password" autoComplete="current-password" required maxLength={128} value={senha} disabled={enviando} onChange={e => setSenha(e.target.value)} />
      <button className="botao-acao" type="submit" disabled={enviando}>{enviando ? 'Entrando...' : 'Entrar'}</button>
    </form><p className="nota-acesso">Não há cadastro público. Solicite uma conta ao administrador do TI.</p>
  </section></main>
}
