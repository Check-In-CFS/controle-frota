import { useState, Suspense } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard,
  Truck,
  Castle,
  Wrench,
  Fuel,
  Briefcase,
  Package,
  FileText,
  CheckSquare,
  BarChart3,
  Users,
  LogOut,
  Wallet,
  ScrollText,
  Menu,
  X,
} from 'lucide-react'
import { useAuth } from '../services/auth'
import Carregando from './Carregando'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true, ocultarPara: ['mecanico'] },
  { to: '/maquinas', label: 'Máquinas', icon: Truck, ocultarPara: ['diretor', 'mecanico'] },
  { to: '/manutencoes', label: 'Manutenções', icon: Wrench, ocultarPara: ['diretor'] },
  { to: '/abastecimentos', label: 'Abastecimentos', icon: Fuel, ocultarPara: ['diretor'] },
  { to: '/fornecedores', label: 'Fornecedores', icon: Briefcase, ocultarPara: ['diretor', 'mecanico'] },
  { to: '/notas-fiscais', label: 'Notas Fiscais', icon: FileText, ocultarPara: ['diretor'] },
  { to: '/estoque', label: 'Estoque', icon: Package },
  { to: '/checklist', label: 'Checklist', icon: CheckSquare, ocultarPara: ['diretor'] },
  { to: '/financeiro', label: 'Financeiro', icon: Wallet, ocultarPara: ['mecanico'] },
  { to: '/relatorios', label: 'Relatórios', icon: BarChart3, ocultarPara: ['mecanico'] },
]

const LABEL_PAPEL = {
  admin: 'Administrador',
  mecanico: 'Mecânico',
  diretor: 'Diretor',
  observador: 'Observador',
}

function iniciais(nome) {
  return (nome || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('')
}

export default function Layout() {
  const { auth, logout, isAdmin, isObservador } = useAuth()
  const navigate = useNavigate()
  const [menuAberto, setMenuAberto] = useState(false)

  // Observador (modo demo) vê tudo; os demais papéis têm módulos ocultados conforme a permissão.
  const itensVisiveis = NAV_ITEMS.filter(
    (item) => isObservador || !item.ocultarPara?.includes(auth?.papel)
  )

  function handleLogout() {
    logout()
    navigate('/login')
  }

  function fecharMenu() {
    setMenuAberto(false)
  }

  return (
    <div className="flex h-screen bg-papel overflow-hidden">
      {/* Fundo escurecido atrás do menu, só em tela pequena quando aberto */}
      {menuAberto && (
        <div onClick={fecharMenu} className="fixed inset-0 bg-tinta/60 z-30 md:hidden" />
      )}

      <aside
        className={`fixed md:static inset-y-0 left-0 z-40 w-72 md:w-64 bg-tinta text-white flex flex-col shrink-0
          transform transition-transform duration-200 ease-in-out
          ${menuAberto ? 'translate-x-0' : '-translate-x-full'} md:translate-x-0`}
      >
        <div className="flex items-center justify-between gap-2 px-5 pt-6 pb-5">
          <div className="flex items-center gap-3">
            <span className="m-marca" aria-hidden="true"><Castle size={22} strokeWidth={2.4} /></span>
            <span className="leading-none">
              <span className="block font-titulo font-bold uppercase tracking-[0.08em] text-castelo text-xs">Castelo Forte</span>
              <span className="block font-titulo font-bold uppercase text-[1.35rem] tracking-[0.01em] mt-1">Controle de Frota</span>
            </span>
          </div>
          <button onClick={fecharMenu} className="md:hidden text-white/70 hover:text-white" aria-label="Fechar" title="Fechar">
            <X size={22} />
          </button>
        </div>
        <div className="d-faixa mx-5 rounded-full opacity-90" aria-hidden="true" />

        <nav className="flex-1 px-3 py-5 space-y-1 overflow-y-auto" aria-label="Módulos">
          {itensVisiveis.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} onClick={fecharMenu} className="d-nav-item">
              <Icon size={18} strokeWidth={2.2} />
              {label}
            </NavLink>
          ))}

          {isAdmin && (
            <>
              <p className="px-3 pt-5 pb-1.5 font-titulo font-bold uppercase tracking-[0.12em] text-[0.7rem] text-white/40">Administração</p>
              <NavLink to="/usuarios" onClick={fecharMenu} className="d-nav-item">
                <Users size={18} strokeWidth={2.2} />
                Usuários
              </NavLink>
              <NavLink to="/logs" onClick={fecharMenu} className="d-nav-item">
                <ScrollText size={18} strokeWidth={2.2} />
                Central de Logs
              </NavLink>
            </>
          )}
        </nav>

        <div className="p-3 border-t border-white/10">
          <div className="flex items-center gap-3 px-2 py-2">
            <span className="w-9 h-9 rounded-full bg-castelo text-tinta font-titulo font-bold text-sm flex items-center justify-center shrink-0" aria-hidden="true">
              {iniciais(auth?.nome)}
            </span>
            <span className="min-w-0">
              <span className="block text-sm font-semibold truncate">{auth?.nome}</span>
              <span className="block text-xs text-white/55">{LABEL_PAPEL[auth?.papel] || auth?.papel}</span>
            </span>
          </div>
          <button onClick={handleLogout} className="d-nav-item w-full mt-1">
            <LogOut size={18} strokeWidth={2.2} />
            Sair
          </button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        {/* Barra superior, só em tela pequena */}
        <div className="md:hidden shrink-0 bg-tinta text-white">
          <div className="flex items-center gap-3 px-4 py-3">
            <button onClick={() => setMenuAberto(true)} className="m-icone-botao" aria-label="Abrir menu" title="Abrir menu">
              <Menu size={22} />
            </button>
            <span className="font-titulo font-bold uppercase text-lg tracking-[0.02em]">Controle de Frota</span>
          </div>
          <div className="d-faixa" aria-hidden="true" />
        </div>

        <main className="flex-1 overflow-y-auto flex flex-col">
          <div className="d-faixa hidden md:block shrink-0" aria-hidden="true" />
          {isObservador && (
            <div className="bg-castelo-claro border-b border-castelo/40 text-[#5a4500] text-xs sm:text-sm px-4 sm:px-8 py-2.5 flex items-center justify-between shrink-0">
              <span>👁️ Modo Observador — visualização com dados de demonstração, sem acesso ao banco real.</span>
            </div>
          )}
          <div className="flex-1 p-4 sm:p-6 md:p-10 w-full max-w-[1400px] mx-auto">
            <Suspense fallback={<Carregando linhas={5} />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </div>
    </div>
  )
}
