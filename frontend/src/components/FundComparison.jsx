import { useState, useMemo } from 'react'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
} from 'chart.js'
import { Line } from 'react-chartjs-2'
import { simulateFunds } from '../api/client'

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip, Legend)

// Palette — one colour per fund, cycling if more than 8
const FUND_COLORS = [
  '#1D9E75', '#3B82F6', '#F59E0B', '#EF4444',
  '#8B5CF6', '#EC4899', '#14B8A6', '#F97316',
]

function fmtINR(n) {
  return '₹' + Math.round(n).toLocaleString('en-IN')
}

function fmtPct(n) {
  return (n >= 0 ? '+' : '') + n.toFixed(2) + '%'
}

// ── Section 1: NAV Growth Chart ───────────────────────────────────────────────

function NavChart({ navHistory }) {
  const funds = Object.keys(navHistory)
  const [visible, setVisible] = useState(() => Object.fromEntries(funds.map(f => [f, true])))

  // Build a unified sorted date axis
  const allDates = useMemo(() => {
    const set = new Set()
    for (const pts of Object.values(navHistory)) pts.forEach(p => set.add(p.date))
    return Array.from(set).sort()
  }, [navHistory])

  const datasets = funds.map((fund, i) => {
    const color = FUND_COLORS[i % FUND_COLORS.length]
    const navMap = Object.fromEntries(navHistory[fund].map(p => [p.date, p.nav]))
    // Forward-fill so the line doesn't have gaps
    let last = null
    const data = allDates.map(d => {
      if (navMap[d] !== undefined) last = navMap[d]
      return last
    })
    return {
      label: fund,
      data,
      borderColor: color,
      backgroundColor: color + '18',
      borderWidth: 2,
      pointRadius: 0,
      tension: 0.4,
      hidden: !visible[fund],
    }
  })

  const chartData = { labels: allDates, datasets }

  const options = {
    responsive: true,
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: { display: false },
      tooltip: {
        callbacks: {
          label: ctx => {
            const start = ctx.dataset.data[0]
            const cur   = ctx.parsed.y
            if (!start || !cur) return `${ctx.dataset.label}: ₹${cur}`
            const chg = (((cur - start) / start) * 100).toFixed(1)
            return `${ctx.dataset.label}: ₹${cur?.toFixed(2)} (${chg >= 0 ? '+' : ''}${chg}%)`
          },
        },
      },
    },
    scales: {
      x: {
        ticks: {
          maxTicksLimit: 8,
          color: '#6b7280',
          font: { size: 11 },
          maxRotation: 0,
        },
        grid: { color: '#f3f4f6' },
      },
      y: {
        ticks: { color: '#6b7280', font: { size: 11 }, callback: v => '₹' + v },
        grid: { color: '#f3f4f6' },
      },
    },
  }

  if (!funds.length || !allDates.length) {
    return (
      <div className="flex items-center justify-center py-10 text-on-surface-variant text-sm">
        NAV history unavailable
      </div>
    )
  }

  return (
    <div>
      {/* Custom legend with toggle checkboxes */}
      <div className="flex flex-wrap gap-3 mb-4">
        {funds.map((fund, i) => {
          const color = FUND_COLORS[i % FUND_COLORS.length]
          return (
            <button
              key={fund}
              onClick={() => setVisible(v => ({ ...v, [fund]: !v[fund] }))}
              className={`flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-medium border transition-all ${
                visible[fund]
                  ? 'bg-stone-100 border-stone-200 text-stone-800'
                  : 'bg-transparent border-stone-200 text-stone-400'
              }`}
            >
              <span
                className="w-3 h-3 rounded-full flex-shrink-0"
                style={{ background: visible[fund] ? color : '#d1d5db' }}
              />
              {fund.length > 30 ? fund.slice(0, 28) + '…' : fund}
            </button>
          )
        })}
      </div>
      <Line data={chartData} options={options} />
    </div>
  )
}

// ── Section 2: Hypothetical Simulator ────────────────────────────────────────

function HypotheticalSimulator({ hypothetical, sessionId, onUpdate }) {
  const [amount, setAmount]   = useState(10000)
  const [loading, setLoading] = useState(false)
  const [error, setError]     = useState(null)
  const [data, setData]       = useState(hypothetical)

  async function handleCalculate() {
    if (!amount || amount <= 0) return
    setLoading(true)
    setError(null)
    try {
      const res = await simulateFunds(sessionId, amount)
      setData(res.hypothetical || {})
      onUpdate?.(res.hypothetical)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const funds = Object.keys(data || {})

  return (
    <div>
      <p className="text-sm text-on-surface-variant mb-4">
        See how much any amount would be worth today if invested at the start of your portfolio.
      </p>

      {/* Input row */}
      <div className="flex items-center gap-3 mb-6">
        <div className="flex items-center border border-outline-variant/40 rounded-lg overflow-hidden bg-white">
          <span className="px-3 py-2.5 text-on-surface-variant text-sm font-medium bg-stone-50 border-r border-outline-variant/40">
            ₹
          </span>
          <input
            type="number"
            value={amount}
            step={1000}
            min={1}
            onChange={e => setAmount(Number(e.target.value))}
            className="px-3 py-2.5 text-sm w-32 outline-none bg-white text-on-surface"
          />
        </div>
        <button
          onClick={handleCalculate}
          disabled={loading}
          className="px-4 py-2.5 bg-primary text-white rounded-lg text-sm font-medium hover:bg-[#168a63] transition-colors disabled:opacity-50 cursor-pointer active:scale-95"
        >
          {loading ? 'Calculating…' : 'Calculate'}
        </button>
        {error && <span className="text-xs text-red-500">{error}</span>}
      </div>

      {/* Results grid */}
      {funds.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {funds.map((fund, i) => {
            const h    = data[fund]
            const pos  = h.return_percent >= 0
            const color = FUND_COLORS[i % FUND_COLORS.length]
            const months = Math.round(
              (new Date(h.end_date) - new Date(h.start_date)) / (1000 * 60 * 60 * 24 * 30)
            )
            return (
              <div
                key={fund}
                className="border border-outline-variant/30 rounded-xl p-4 bg-white"
                style={{ borderLeftColor: color, borderLeftWidth: 3 }}
              >
                <p className="text-xs font-semibold text-on-surface-variant uppercase tracking-wider mb-2 truncate">
                  {fund}
                </p>
                <p className="text-sm text-on-surface font-medium">
                  {fmtINR(h.invested)}
                  <span className="mx-1.5 text-on-surface-variant">→</span>
                  <span className="font-bold">{fmtINR(h.current_value)}</span>
                </p>
                <p
                  className={`text-xl font-bold mt-1 ${pos ? 'text-[#1D9E75]' : 'text-red-500'}`}
                >
                  {fmtPct(h.return_percent)}
                </p>
                <p className="text-xs text-on-surface-variant mt-1">Over {months} months</p>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

// ── Section 3: Peer Comparison ────────────────────────────────────────────────

const MEDAL = ['🥇', '🥈', '🥉']
const MEDAL_COLOR = ['text-yellow-500', 'text-stone-400', 'text-amber-700']

function PeerRow({ fund, peer, fundColor }) {
  const pct        = peer.percentile ?? 50
  const yourReturn = peer.your_return_percent ?? 0
  const topReturn  = peer.top_funds?.[0]?.return_percent ?? yourReturn

  return (
    <div className="border border-outline-variant/30 rounded-xl p-5 bg-white mb-4">
      {/* Fund name + category badge */}
      <div className="flex items-center gap-3 mb-4">
        <span
          className="w-2.5 h-2.5 rounded-full flex-shrink-0"
          style={{ background: fundColor }}
        />
        <span className="font-semibold text-sm text-on-surface">{fund}</span>
        <span className="ml-auto px-2.5 py-0.5 bg-secondary-container text-on-secondary-container rounded-full text-xs font-medium">
          {peer.category}
        </span>
      </div>

      {/* Rank bar */}
      <div className="mb-4">
        <div className="flex justify-between text-xs text-on-surface-variant mb-1">
          <span>Rank #{peer.your_rank} of {peer.total_in_category}</span>
          <span>{pct}th percentile</span>
        </div>
        <div className="relative h-3 bg-stone-100 rounded-full overflow-hidden">
          <div
            className="absolute inset-y-0 left-0 rounded-full transition-all"
            style={{ width: `${pct}%`, background: fundColor }}
          />
        </div>
        <div className="flex justify-between mt-1">
          <span className="text-[10px] text-on-surface-variant">Worst</span>
          <span
            className="text-[10px] font-semibold"
            style={{ color: fundColor, marginLeft: `${Math.max(0, pct - 8)}%` }}
          >
            You are here
          </span>
          <span className="text-[10px] text-on-surface-variant">Best</span>
        </div>
        <div className="flex justify-between mt-2 text-xs">
          <span className="text-on-surface-variant">Your return</span>
          <span
            className={`font-semibold ${yourReturn >= 0 ? 'text-[#1D9E75]' : 'text-red-500'}`}
          >
            {fmtPct(yourReturn)}
          </span>
        </div>
      </div>

      {/* Top 3 leaderboard */}
      {peer.top_funds?.length > 0 && (
        <div className="border-t border-outline-variant/20 pt-3">
          <p className="text-[10px] uppercase tracking-wider text-on-surface-variant mb-2">
            Top in category
          </p>
          <div className="flex flex-col gap-1.5">
            {peer.top_funds.slice(0, 3).map((tf, idx) => (
              <div key={tf.scheme_code || tf.name} className="flex items-center gap-2">
                <span className={`text-sm ${MEDAL_COLOR[idx]}`}>{MEDAL[idx]}</span>
                <span className="text-xs text-on-surface flex-1 truncate">{tf.name}</span>
                <span
                  className={`text-xs font-semibold ${
                    tf.return_percent >= 0 ? 'text-[#1D9E75]' : 'text-red-500'
                  }`}
                >
                  {fmtPct(tf.return_percent)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export default function FundComparison({ analysis, sessionId }) {
  const comparison = analysis?.comparison ?? {}

  const navHistory     = comparison.nav_history    ?? {}
  const hypothetical   = comparison.hypothetical   ?? {}
  const peerComparison = comparison.peer_comparison ?? {}

  const funds = Object.keys(navHistory)

  const [liveHyp, setLiveHyp] = useState(hypothetical)

  if (comparison.status === 'error') {
    return (
      <div className="flex flex-col items-center justify-center py-20 gap-3">
        <span className="material-symbols-outlined text-[2rem] text-on-surface-variant">
          error_outline
        </span>
        <p className="text-on-surface-variant text-sm">
          Fund comparison unavailable: {comparison.error}
        </p>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-6 py-8">

      {/* Section 1 — NAV Growth Chart */}
      <div className="border border-outline-variant/30 rounded-2xl p-6 bg-white">
        <h3 className="text-base font-semibold text-on-surface mb-1">NAV growth — your funds</h3>
        <p className="text-xs text-on-surface-variant mb-5">
          Historical NAV over your portfolio period · weekly data points
        </p>
        <NavChart navHistory={navHistory} />
      </div>

      {/* Section 2 — Hypothetical Simulator */}
      <div className="border border-outline-variant/30 rounded-2xl p-6 bg-white">
        <h3 className="text-base font-semibold text-on-surface mb-1">If I had invested…</h3>
        <HypotheticalSimulator
          hypothetical={liveHyp}
          sessionId={sessionId}
          onUpdate={setLiveHyp}
        />
      </div>

      {/* Section 3 — Peer Comparison */}
      <div className="border border-outline-variant/30 rounded-2xl p-6 bg-white">
        <h3 className="text-base font-semibold text-on-surface mb-1">
          How your funds rank in their category
        </h3>
        <p className="text-xs text-on-surface-variant mb-5">
          Peer returns computed over the same date range as your portfolio
        </p>
        {funds.length === 0 ? (
          <p className="text-sm text-on-surface-variant">No peer data available.</p>
        ) : (
          funds.map((fund, i) => {
            const peer = peerComparison[fund]
            if (!peer) return null
            return (
              <PeerRow
                key={fund}
                fund={fund}
                peer={peer}
                fundColor={FUND_COLORS[i % FUND_COLORS.length]}
              />
            )
          })
        )}
      </div>

    </div>
  )
}
