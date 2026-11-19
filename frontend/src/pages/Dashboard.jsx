import { useEffect, useState } from 'react'
import { useNavigate, Link, Navigate } from 'react-router-dom'
import {
  Truck, CheckCircle2, Wrench, CalendarX, CalendarClock, DollarSign,
  AlertTriangle, Plus, Fuel, FileText, ClipboardCheck, ArrowRight,
} from 'lucide-react'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  BarChart, Bar, PieChart, Pie, Cell, Legend,
} from 'recharts'
import { api } from '../services/api'
import { useAuth } from '../services/auth'
import Carregando from '../components/Carregando'
import { formatarMoeda } from '../utils/formatar'

const NOMES_MES = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']

// paleta Castelo Forte: tinta, amarelo-segurança e neutros quentes (o verde fica só para "ativa")
const CORES_SITUACAO = { ativa: '#1f7a3a', manutencao: '#f2b705', inativa: '#a29b8c', baixada: '#4f4c46' }
const CORES_TIPO = ['#1a1d21', '#f2b705', '#b88a00', '#a29b8c']

const BADGE_SEVERIDADE = {
  alta: 'bg-red-100 text-red-700 border-red-200',
  media: 'bg-castelo-claro text-[#6b5000] border-castelo/40',
  baixa: 'bg-gray-100 text-gray-600 border-gray-200',
}

export default function Dashboard() {
  const { isMecanico, isDiretor } = useAuth()
  const navigate = useNavigate()
  const [resumo, setResumo] = useState(null)
  const [custosPorMes, setCustosPorMes] = useState([])
  const [custosPorCategoria, setCustosPorCategoria] = useState([])
  const [frotaPorSituacao, setFrotaPorSituacao] = useState([])
  const [frotaPorTipo, setFrotaPorTipo] = useState([])
  const [alertas, setAlertas] = useState([])
  const [topCustos, setTopCustos] = useState([])
  const [carregando, setCarregando] = useState(true)
  const [erro, setErro] = useState(null)

  useEffect(() => {
    Promise.all([
      api.get('/dashboard/resumo'),
      api.get('/dashboard/custos-por-mes'),
      api.get('/dashboard/custos-por-categoria'),
      api.get('/dashboard/frota-por-situacao'),
      api.get('/dashboard/frota-por-tipo'),
      api.get('/dashboard/alertas'),
      api.get('/dashboard/top-custos-maquinas'),
    ])
      .then(([r1, r2, r3, r4, r5, r6, r7]) => {
        setResumo(r1.data)
        setCustosPorMes(r2.data.map((c) => ({ label: `${NOMES_MES[c.mes - 1]}/${String(c.ano).slice(2)}`, total: c.total })))
        setCustosPorCategoria(r3.data)
        setFrotaPorSituacao(r4.data)
        setFrotaPorTipo(r5.data)
        setAlertas(r6.data)
        setTopCustos(r7.data)
      })
      .catch(() => setErro('Não foi possível carregar o dashboard. Verifique se a API está rodando.'))
      .finally(() => setCarregando(false))
  }, [])

  function irComAtalho(rota) {
    navigate(rota, { state: { abrirNovo: true } })
  }

  // Mecânico não vê o Dashboard -- vai direto para a área operacional dele
  if (isMecanico) return <Navigate to="/manutencoes" replace />

  return (
    <div>
      <h1 className="d-titulo mb-1">Dashboard</h1>
      <p className="text-gray-500 text-sm mt-2 mb-7">
        Visão geral da frota, atualizada em tempo real a partir dos módulos cadastrados.
      </p>

      {erro && <div className="bg-red-50 text-red-700 text-sm px-4 py-3 rounded-lg mb-4">{erro}</div>}
      {carregando && <Carregando />}

      {/* ---------- Atalhos rápidos ---------- */}
      {/* Diretor tem acesso só de visualização -- não faz sentido oferecer atalhos de criação */}
      {!isDiretor && (
        <div className="flex flex-wrap gap-3 mb-6">
          <AtalhoRapido icone={Wrench} label="Nova Manutenção" onClick={() => irComAtalho('/manutencoes')} />
          <AtalhoRapido icone={Fuel} label="Novo Abastecimento" onClick={() => irComAtalho('/abastecimentos')} />
          <AtalhoRapido icone={FileText} label="Nova Nota Fiscal" onClick={() => irComAtalho('/notas-fiscais')} />
          <AtalhoRapido icone={ClipboardCheck} label="Executar Checklist" onClick={() => navigate('/checklist')} />
        </div>
      )}

      {/* ---------- Cards de resumo ---------- */}
      {resumo && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4 mb-6">
          <Card destaque icone={Truck} cor="bg-castelo text-tinta" valor={resumo.total_maquinas} label="Total de Máquinas" />
          <Card icone={CheckCircle2} cor="bg-[#e6f4ea] text-sucesso" valor={resumo.maquinas_ativas} label="Máquinas Ativas" />
          <Card icone={Wrench} cor="bg-castelo-claro text-[#7a5c00]" valor={resumo.em_manutencao} label="Em Manutenção" />
          <Card icone={CalendarX} cor="bg-[#fde9e7] text-perigo" valor={resumo.preventivas_vencidas} label="Preventivas Vencidas" />
          <Card icone={CalendarClock} cor="bg-castelo-claro text-[#7a5c00]" valor={resumo.preventivas_proximas} label="Preventivas Próximas" />
          <Card icone={DollarSign} cor="bg-gray-100 text-tinta" valor={formatarMoeda(resumo.custos_mes)} label="Custos do Mês" />
        </div>
      )}

      {/* ---------- Alertas operacionais + Top custos ---------- */}
      <div className="grid md:grid-cols-3 gap-6 mb-6">
        <div className="md:col-span-2 bg-white border border-gray-200 rounded-2xl p-5">
          <h3 className="d-secao-titulo mb-4 flex items-center gap-2">
            <AlertTriangle size={17} className="text-castelo-escuro" /> Alertas Operacionais
          </h3>
          {alertas.length === 0 ? (
            <p className="text-center text-gray-500 py-10">Nenhum alerta no momento. Tudo em dia.</p>
          ) : (
            <div className="space-y-2">
              {alertas.map((a, i) => (
                <div key={i} className={`flex items-center justify-between px-3 py-2 rounded-lg border text-sm ${BADGE_SEVERIDADE[a.severidade] || 'bg-gray-50 border-gray-200'}`}>
                  <span><strong>{a.maquina_codigo}</strong> — {a.descricao}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white border border-gray-200 rounded-2xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="d-secao-titulo">Top 5 · Custo do Mês</h3>
            <Link to="/financeiro" className="text-xs font-semibold text-tinta underline decoration-castelo decoration-2 underline-offset-4 hover:decoration-tinta flex items-center gap-0.5">
              Ver mais <ArrowRight size={12} />
            </Link>
          </div>
          {topCustos.length === 0 ? (
            <p className="text-center text-gray-500 py-10 text-sm">Sem custos este mês.</p>
          ) : (
            <div className="space-y-2">
              {topCustos.map((m, i) => (
                <div key={m.maquina_id} className="flex items-center justify-between text-sm">
                  <span className="text-gray-600">{i + 1}. {m.codigo}</span>
                  <span className="font-medium text-gray-800">{formatarMoeda(m.total)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* ---------- Composição da frota ---------- */}
      <div className="grid md:grid-cols-2 gap-6 mb-6">
        <div className="bg-white border border-gray-200 rounded-2xl p-5">
          <h3 className="d-secao-titulo mb-4">Frota por Situação</h3>
          {frotaPorSituacao.length === 0 ? (
            <p className="text-center text-gray-500 py-16">Nenhuma máquina cadastrada.</p>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <PieChart>
                <Pie data={frotaPorSituacao} dataKey="total" nameKey="label" cx="50%" cy="50%" outerRadius={80} stroke="#fff" strokeWidth={2} label>
                  {frotaPorSituacao.map((entry, i) => (
                    <Cell key={i} fill={CORES_SITUACAO[entry.situacao] || '#a29b8c'} />
                  ))}
                </Pie>
                <Tooltip />
                <Legend formatter={textoLegenda} />
              </PieChart>
            </ResponsiveContainer>
          )}
        </div>

        <div className="bg-white border border-gray-200 rounded-2xl p-5">
          <h3 className="d-secao-titulo mb-4">Frota por Tipo</h3>
          {frotaPorTipo.length === 0 ? (
            <p className="text-center text-gray-500 py-16">Nenhuma máquina cadastrada.</p>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <PieChart>
                <Pie data={frotaPorTipo} dataKey="total" nameKey="label" cx="50%" cy="50%" outerRadius={80} stroke="#fff" strokeWidth={2} label>
                  {frotaPorTipo.map((entry, i) => (
                    <Cell key={i} fill={CORES_TIPO[i % CORES_TIPO.length]} />
                  ))}
                </Pie>
                <Tooltip />
                <Legend formatter={textoLegenda} />
              </PieChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>

      {/* ---------- Custos ao longo do tempo ---------- */}
      <div className="grid md:grid-cols-2 gap-6">
        <div className="bg-white border border-gray-200 rounded-2xl p-5">
          <h3 className="d-secao-titulo mb-4">Custos ao Longo do Tempo (últimos 6 meses)</h3>
          {custosPorMes.every((c) => c.total === 0) ? (
            <p className="text-center text-gray-500 py-16">Nenhum custo registrado no período.</p>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={custosPorMes}>
                <CartesianGrid strokeDasharray="3 3" stroke="#ece6d8" />
                <XAxis dataKey="label" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} />
                <Tooltip formatter={(v) => formatarMoeda(v)} />
                <Line type="monotone" dataKey="total" stroke="#1a1d21" strokeWidth={2.5} dot={{ r: 4, fill: '#f2b705', stroke: '#1a1d21', strokeWidth: 2 }} activeDot={{ r: 6, fill: '#f2b705', stroke: '#1a1d21', strokeWidth: 2 }} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>

        <div className="bg-white border border-gray-200 rounded-2xl p-5">
          <h3 className="d-secao-titulo mb-4">Custos por Categoria (últimos 6 meses)</h3>
          {custosPorCategoria.every((c) => c.total === 0) ? (
            <p className="text-center text-gray-500 py-16">Nenhum custo registrado no período.</p>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={custosPorCategoria}>
                <CartesianGrid strokeDasharray="3 3" stroke="#ece6d8" />
                <XAxis dataKey="categoria" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} />
                <Tooltip formatter={(v) => formatarMoeda(v)} />
                <Bar dataKey="total" fill="#f2b705" stroke="#1a1d21" strokeWidth={1.5} radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>
    </div>
  )
}

// legenda sempre em tinta: a cor da série fica só no quadradinho (amarelo em branco é ilegível)
function textoLegenda(valor) {
  return <span style={{ color: '#25262a', fontWeight: 500 }}>{valor}</span>
}

function Card({ icone: Icone, cor, valor, label, destaque = false }) {
  return (
    <div className={`relative overflow-hidden rounded-2xl p-4 border ${destaque ? 'bg-tinta border-tinta text-white' : 'bg-white border-gray-200'}`}>
      <div className={`w-9 h-9 rounded-lg flex items-center justify-center mb-4 ${cor}`}>
        <Icone size={18} strokeWidth={2.3} />
      </div>
      <div className={`d-numero ${destaque ? 'text-castelo' : 'text-tinta'}`}>{valor}</div>
      <div className={`text-xs font-semibold uppercase tracking-[0.06em] mt-1.5 ${destaque ? 'text-white/70' : 'text-gray-500'}`}>{label}</div>
      {destaque && <div className="d-faixa absolute inset-x-0 bottom-0" aria-hidden="true" />}
    </div>
  )
}

function AtalhoRapido({ icone: Icone, label, onClick }) {
  return (
    <button
      onClick={onClick}
      className="group flex items-center gap-2.5 bg-white border-2 border-tinta rounded-xl pl-2 pr-4 py-2 text-sm font-semibold text-tinta hover:bg-castelo-claro transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-tinta"
    >
      <span className="w-7 h-7 rounded-lg bg-tinta text-castelo flex items-center justify-center group-hover:bg-castelo group-hover:text-tinta transition-colors">
        <Plus size={15} strokeWidth={2.8} />
      </span>
      <Icone size={16} />
      {label}
    </button>
  )
}
