import { useEffect, useState, useCallback } from 'react'
import { useLocation, useSearchParams } from 'react-router-dom'
import { Search, Plus, Pencil, Trash2 } from 'lucide-react'
import { listarMaquinas, listarCentrosDespesa } from '../services/maquinas'
import { api, extrairMensagemErro } from '../services/api'
import { listarNotasFiscais, criarNotaFiscal, atualizarNotaFiscal, excluirNotaFiscal, labelTipoNota, TIPOS_NOTA } from '../services/notasFiscais'
import NotaFiscalModal from '../components/NotaFiscalModal'
import NotaFiscalDetalheModal from '../components/NotaFiscalDetalheModal'
import EntradaMercadoriaModal from '../components/EntradaMercadoriaModal'
import { useAuth } from '../services/auth'
import AcessoNegado from '../components/AcessoNegado'
import { useDialogo } from '../components/DialogoProvider'
import Carregando from '../components/Carregando'
import NotasFiscaisMecanico from './NotasFiscaisMecanico'
import { formatarMoeda, formatarData } from '../utils/formatar'

function NotasFiscaisGestao() {
  const { isAdmin, isDiretor } = useAuth()
  const { confirmar } = useDialogo()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const [notas, setNotas] = useState([])
  const [maquinas, setMaquinas] = useState([])
  const [maquinasDisponiveis, setMaquinasDisponiveis] = useState([])
  const [fornecedores, setFornecedores] = useState([])
  const [centrosDespesa, setCentrosDespesa] = useState([])
  const [carregando, setCarregando] = useState(true)
  const [erroAcao, setErroAcao] = useState(null)

  const [busca, setBusca] = useState('')
  const [tipo, setTipo] = useState('')
  const [maquinaId, setMaquinaId] = useState('')
  // vindo da tela de Fornecedores (/notas-fiscais?fornecedor=ID) já abre filtrado
  const [fornecedorId, setFornecedorId] = useState(searchParams.get('fornecedor') || '')
  const [dataInicio, setDataInicio] = useState('')
  const [dataFim, setDataFim] = useState('')

  const [modalAberto, setModalAberto] = useState(false)
  const [editando, setEditando] = useState(null)

  // Atalho rápido do Dashboard ("Nova Nota Fiscal") já abre o formulário direto
  useEffect(() => {
    if (location.state?.abrirNovo) {
      setModalAberto(true)
      window.history.replaceState({}, document.title)
    }
  }, [location.state])
  const [visualizando, setVisualizando] = useState(null)
  const [darEntrada, setDarEntrada] = useState(null)

  useEffect(() => {
    // lista completa: usada no filtro (permite ver histórico de máquinas inativas/baixadas)
    listarMaquinas().then(setMaquinas).catch(() => {})
    // só ativas/em manutenção: usada no formulário de nova nota fiscal
    listarMaquinas({ apenas_disponiveis: true }).then(setMaquinasDisponiveis).catch(() => {})
    api.get('/fornecedores').then((r) => setFornecedores(r.data)).catch(() => {})
    listarCentrosDespesa().then(setCentrosDespesa).catch(() => {})
  }, [])

  const carregar = useCallback(async () => {
    setCarregando(true)
    try {
      const dados = await listarNotasFiscais({
        busca: busca || undefined,
        tipo: tipo || undefined,
        maquina_id: maquinaId || undefined,
        fornecedor_id: fornecedorId || undefined,
        data_inicio: dataInicio || undefined,
        data_fim: dataFim || undefined,
      })
      setNotas(dados)
    } finally {
      setCarregando(false)
    }
  }, [busca, tipo, maquinaId, fornecedorId, dataInicio, dataFim])

  useEffect(() => {
    const timer = setTimeout(carregar, 300)
    return () => clearTimeout(timer)
  }, [carregar])

  async function salvar(payload) {
    if (editando) await atualizarNotaFiscal(editando.id, payload)
    else await criarNotaFiscal(payload)
    setModalAberto(false)
    setEditando(null)
    carregar()
  }

  async function excluir(n) {
    const ok = await confirmar({
      titulo: 'Excluir nota fiscal',
      mensagem: `Quer mesmo excluir a nota ${n.numero}/${n.serie}? Essa ação não pode ser desfeita.`,
      textoConfirmar: 'Excluir',
      perigo: true,
    })
    if (!ok) return
    setErroAcao(null)
    try {
      await excluirNotaFiscal(n.id)
      carregar()
    } catch (err) {
      setErroAcao(extrairMensagemErro(err, 'Não foi possível excluir esta nota fiscal.'))
    }
  }

  function fornecedorCriado(novoFornecedor) {
    setFornecedores((atual) =>
      atual.some((f) => f.id === novoFornecedor.id) ? atual : [...atual, novoFornecedor]
    )
  }

  const total = notas.reduce((soma, n) => soma + (n.valor_total || 0), 0)

  if (isDiretor) return <AcessoNegado mensagem="Você não tem permissão para acessar este módulo." />

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="d-titulo">Notas Fiscais</h1>
        <button
          onClick={() => { setEditando(null); setModalAberto(true) }}
          className="flex items-center gap-2 d-botao-primario px-4 py-2 rounded-lg text-sm"
        >
          <Plus size={16} /> Nova Nota Fiscal
        </button>
      </div>

      <div className="relative mb-4">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" size={18} />
        <input
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Pesquisar por número"
          className="w-full pl-10 pr-4 py-2.5 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-castelo/50 focus:border-tinta"
        />
      </div>

      <div className="flex flex-wrap gap-4 mb-4">
        <FiltroSelect label="Tipo" value={tipo} onChange={setTipo} opcoes={TIPOS_NOTA} />
        <FiltroSelect label="Máquina" value={maquinaId} onChange={setMaquinaId}
          opcoes={maquinas.map((m) => ({ value: m.id, label: m.codigo }))} />
        <FiltroSelect label="Fornecedor" value={fornecedorId} onChange={setFornecedorId}
          opcoes={fornecedores.map((f) => ({ value: String(f.id), label: f.nome }))} />
        <label className="flex flex-col gap-1">
          <span className="text-xs text-gray-500">Período de</span>
          <input type="date" value={dataInicio} onChange={(e) => setDataInicio(e.target.value)}
            className="border border-gray-200 rounded-lg px-3 py-2 text-sm" />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-xs text-gray-500">até</span>
          <input type="date" value={dataFim} onChange={(e) => setDataFim(e.target.value)}
            className="border border-gray-200 rounded-lg px-3 py-2 text-sm" />
        </label>
      </div>

      {erroAcao && <div className="bg-red-50 text-red-700 text-sm px-4 py-3 rounded-lg mb-4">{erroAcao}</div>}

      {!carregando && (
        <p className="text-sm text-gray-500 mb-3">
          Total no filtro atual: {notas.length} nota(s) — {formatarMoeda(total)}
        </p>
      )}

      <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-gray-50 text-left text-gray-500 border-b border-gray-200">
              <Th>Número / Série</Th><Th>Data Emissão</Th><Th>Fornecedor</Th>
              <Th>Tipo</Th><Th>Valor Total</Th><Th>Centro de Despesa</Th><Th>Máquinas</Th><Th className="text-right">Ações</Th>
            </tr>
          </thead>
          <tbody>
            {carregando && <tr><td colSpan={8}><Carregando linhas={4} /></td></tr>}
            {!carregando && notas.length === 0 && (
              <tr><td colSpan={8} className="text-center py-8 text-gray-500">Nenhuma nota fiscal encontrada.</td></tr>
            )}
            {!carregando && notas.map((n) => (
              <tr
                key={n.id}
                onClick={() => setVisualizando(n)}
                className="border-b border-gray-100 last:border-0 hover:bg-gray-50/50 cursor-pointer"
              >
                <Td className="font-medium text-gray-700">{n.numero} / {n.serie}</Td>
                <Td>{formatarData(n.data_emissao)}</Td>
                <Td>{n.fornecedor_nome || '—'}</Td>
                <Td>{labelTipoNota(n.tipo)}</Td>
                <Td>{formatarMoeda(n.valor_total)}</Td>
                <Td>{centrosDespesa.find((c) => c.id === n.centro_despesa_id)?.nome || '—'}</Td>
                <Td>{n.maquinas.length > 0 ? n.maquinas.join(', ') : '—'}</Td>
                <Td className="text-right">
                  <button
                    onClick={(e) => { e.stopPropagation(); setEditando(n); setModalAberto(true) }}
                    className="text-gray-500 hover:text-primary mr-3"
                    title="Editar"
                  >
                    <Pencil size={16} />
                  </button>
                  {isAdmin && (
                    <button
                      onClick={(e) => { e.stopPropagation(); excluir(n) }}
                      className="text-gray-500 hover:text-red-600"
                      title="Excluir"
                    >
                      <Trash2 size={16} />
                    </button>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {modalAberto && (
        <NotaFiscalModal
          nota={editando}
          maquinas={editando ? maquinas : maquinasDisponiveis}
          fornecedores={fornecedores}
          centrosDespesa={centrosDespesa}
          onClose={() => setModalAberto(false)}
          onSave={salvar}
          onFornecedorCriado={fornecedorCriado}
        />
      )}

      {darEntrada && (
        <EntradaMercadoriaModal
          nota={darEntrada}
          onClose={() => setDarEntrada(null)}
          onConcluido={(atualizada) => { setDarEntrada(null); setVisualizando(atualizada); carregar() }}
        />
      )}

      {visualizando && !modalAberto && (
        <NotaFiscalDetalheModal
          nota={visualizando}
          centrosDespesa={centrosDespesa}
          onClose={() => setVisualizando(null)}
          onEntrada={isDiretor ? undefined : () => { setDarEntrada(visualizando); setVisualizando(null) }}
          onEditar={() => {
            setEditando(visualizando)
            setVisualizando(null)
            setModalAberto(true)
          }}
        />
      )}
    </div>
  )
}

function FiltroSelect({ label, value, onChange, opcoes }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs text-gray-500">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="border border-gray-200 rounded-lg px-3 py-2 text-sm bg-white min-w-[150px]"
      >
        <option value="">Todos</option>
        {opcoes.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
    </label>
  )
}

function Th({ children, className = '' }) {
  return <th className={`px-4 py-3 font-medium ${className}`}>{children}</th>
}

function Td({ children, className = '' }) {
  return <td className={`px-4 py-3 ${className}`}>{children}</td>
}

// Mecânico tem uma tela própria (lançar e consultar); admin/diretor usam a de gestão.
export default function NotasFiscais() {
  const { isMecanico } = useAuth()
  return isMecanico ? <NotasFiscaisMecanico /> : <NotasFiscaisGestao />
}
