import { createContext, useContext, useState, useCallback, useEffect } from 'react'
import { api } from './api'

const AuthContext = createContext(null)

// Renova a sessão "manter conectado" quando ela já tem mais de 12 h (o prazo volta a 30 dias).
const RENOVAR_APOS_MS = 12 * 60 * 60 * 1000

// Lê o conteúdo do token sem validar (a validação é sempre do servidor); só para saber a idade dele
function lerToken(token) {
  try {
    const base = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    return JSON.parse(atob(base))
  } catch {
    return null
  }
}

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(() => {
    const salvo = localStorage.getItem('auth')
    return salvo ? JSON.parse(salvo) : null
  })

  const login = useCallback(async (usuario, senha, lembrar = false) => {
    const { data } = await api.post('/auth/login', { usuario, senha, lembrar })
    const sessao = { token: data.token, usuario: data.usuario, nome: data.nome, papel: data.papel }
    localStorage.setItem('auth', JSON.stringify(sessao))
    setAuth(sessao)
    return sessao
  }, [])

  const entrarComoObservador = useCallback(() => {
    const sessao = { token: null, usuario: 'observador', nome: 'Observador', papel: 'observador' }
    localStorage.setItem('auth', JSON.stringify(sessao))
    setAuth(sessao)
    return sessao
  }, [])

  // Ao abrir o app (e ao voltar para ele), renova a sessão "manter conectado" que já está velha
  useEffect(() => {
    let renovando = false
    async function renovarSePreciso() {
      const salvo = JSON.parse(localStorage.getItem('auth') || 'null')
      const dados = salvo?.token && lerToken(salvo.token)
      if (!dados?.lembrar || renovando) return
      if (Date.now() - dados.iat * 1000 < RENOVAR_APOS_MS) return
      renovando = true
      try {
        const { data } = await api.post('/auth/renovar')
        const sessao = { ...salvo, token: data.token }
        localStorage.setItem('auth', JSON.stringify(sessao))
        setAuth(sessao)
      } catch {
        // sem internet agora: tenta de novo na próxima abertura (o token atual ainda vale)
      } finally {
        renovando = false
      }
    }
    renovarSePreciso()
    const aoVoltar = () => { if (document.visibilityState === 'visible') renovarSePreciso() }
    document.addEventListener('visibilitychange', aoVoltar)
    return () => document.removeEventListener('visibilitychange', aoVoltar)
  }, [])

  const logout = useCallback(() => {
    localStorage.removeItem('auth')
    setAuth(null)
  }, [])

  const isAdmin = auth?.papel === 'admin'
  const isDiretor = auth?.papel === 'diretor'
  const isMecanico = auth?.papel === 'mecanico'
  const isObservador = auth?.papel === 'observador'

  return (
    <AuthContext.Provider value={{ auth, login, entrarComoObservador, logout, isAdmin, isDiretor, isMecanico, isObservador }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth precisa estar dentro de <AuthProvider>')
  return ctx
}
