import { createContext, useContext } from 'react'

export interface Usuario { id: string; nome: string; perfil: string; permissoes: string[] }
export const ContextoAutenticacao = createContext<{ usuario: Usuario; sair: () => Promise<void> } | null>(null)

export function useAutenticacao() {
  const valor = useContext(ContextoAutenticacao)
  if (!valor) throw new Error('Sessão do dashboard indisponível.')
  return valor
}
