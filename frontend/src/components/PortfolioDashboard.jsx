export default function PortfolioDashboard({ analysis }) {
  const parse   = analysis?.parse    || {}
  const xirr    = analysis?.xirr     || {}
  const overlap = analysis?.overlap  || {}
  const expense = analysis?.expense  || {}
  const bench   = analysis?.benchmark || {}
  const insight = analysis?.insight  || {}

  const summary       = parse.summary || {}
  const fundWiseXirr  = xirr.fund_wise_xirr || {}
  const overlapPairs  = overlap.overlap_pairs || []
  const missedActions = insight.analyst?.action_items || []
  const narrative     = insight.narrative || ''
  const fallbackUsed  = xirr.fallback_used

  const xirrEntries = Object.entries(fundWiseXirr)
  const maxXirr = Math.max(
    ...xirrEntries.map(([, v]) => (v != null ? Math.abs(v) : 0)),
    1
  )

  const alphaPercent  = bench.alpha_percent
  const alphaDisplay  = alphaPercent != null ? `${alphaPercent >= 0 ? '+' : ''}${alphaPercent}%` : null
  const alphaColor    = alphaPercent != null && alphaPercent >= 0 ? 'text-primary' : 'text-error'

  function overlapSeverity(pct) {
    if (pct > 60) return {
      borderCls: 'border-error/30',
      badgeCls:  'bg-error-container text-on-error-container',
      label:     `${pct}% CRITICAL`,
    }
    if (pct >= 30) return {
      borderCls: 'border-tertiary-container/30',
      badgeCls:  'bg-tertiary-fixed text-on-tertiary-fixed-variant',
      label:     `${pct}% MODERATE`,
    }
    return {
      borderCls: 'border-secondary/30',
      badgeCls:  'bg-secondary-container text-on-secondary-container',
      label:     `${pct}% LOW`,
    }
  }

  function xirrBarColor(val) {
    if (val == null) return 'bg-surface-container-high'
    if (val < 0)     return 'bg-error'
    if (val < 12.5)  return 'bg-tertiary-container'
    return 'bg-primary'
  }

  function xirrValueColor(val) {
    if (val == null) return 'text-on-surface-variant'
    if (val < 0)     return 'text-error'
    return 'text-primary'
  }

  const highOverlapCount = overlapPairs.filter((p) => p.overlap_percent > 60).length

  return (
    <div className="mt-8">
      {/* Fallback banner */}
      {fallbackUsed && (
        <div className="mb-8 px-4 py-3 rounded-md bg-[#FAEEDA] text-[#633806] text-[0.875rem] border border-[#BA7517]/20">
          Note: XIRR could not converge — simplified CAGR used. Upload a complete statement for accurate XIRR.
        </div>
      )}

      {/* 4 Metric Cards */}
      <div className="grid grid-cols-4 gap-6 mb-12">
        {/* Portfolio XIRR */}
        <div className="bg-surface-container-lowest border-[0.5px] border-outline-variant/20 p-6 rounded-lg">
          <p className="text-[0.625rem] font-bold uppercase tracking-[0.15em] text-on-surface-variant mb-4">Portfolio XIRR</p>
          <h2 className="text-4xl font-extrabold tracking-tighter text-primary mb-2">
            {xirr.xirr_percent != null ? `${xirr.xirr_percent}%` : '—'}
          </h2>
          <p className="text-[0.75rem] text-on-surface-variant">
            {bench.nifty_xirr_percent != null ? (
              <>Nifty {bench.nifty_xirr_percent}% — <span className={`${alphaColor} font-medium`}>{alphaPercent >= 0 ? 'outperforming' : 'lagging'} {alphaDisplay}</span></>
            ) : 'Annualised returns'}
          </p>
        </div>

        {/* Current Value */}
        <div className="bg-surface-container-lowest border-[0.5px] border-outline-variant/20 p-6 rounded-lg">
          <p className="text-[0.625rem] font-bold uppercase tracking-[0.15em] text-on-surface-variant mb-4">Current Value</p>
          <h2 className="text-4xl font-extrabold tracking-tighter text-on-surface mb-2">
            {summary.current_value != null ? `₹${summary.current_value.toLocaleString('en-IN')}` : '—'}
          </h2>
          <p className="text-[0.75rem] text-on-surface-variant">
            {summary.total_invested != null ? (
              <>{summary.total_invested < 0 ? 'Net flow' : 'Invested'} <span className="text-primary font-medium">₹{Math.abs(summary.total_invested).toLocaleString('en-IN')}</span></>
            ) : 'Total portfolio'}
          </p>
        </div>

        {/* Overlap Score */}
        <div className="bg-surface-container-lowest border-[0.5px] border-outline-variant/20 p-6 rounded-lg">
          <p className="text-[0.625rem] font-bold uppercase tracking-[0.15em] text-on-surface-variant mb-4">Overlap Score</p>
          <div className="flex items-baseline space-x-1">
            <h2 className="text-4xl font-extrabold tracking-tighter text-on-surface">
              {overlap.diversification_score ?? '—'}
            </h2>
            <span className="text-on-surface-variant/40 font-medium">/100</span>
          </div>
          <p className="text-[0.75rem] text-tertiary-container font-medium mt-2">
            {highOverlapCount} high-overlap pair{highOverlapCount !== 1 ? 's' : ''}
          </p>
        </div>

        {/* Annual Fee Drag */}
        <div className="bg-surface-container-lowest border-[0.5px] border-outline-variant/20 p-6 rounded-lg">
          <p className="text-[0.625rem] font-bold uppercase tracking-[0.15em] text-on-surface-variant mb-4">Annual Fee Drag</p>
          <h2 className="text-4xl font-extrabold tracking-tighter text-on-surface mb-2">
            {expense.annual_drag_rupees != null ? `₹${expense.annual_drag_rupees.toLocaleString('en-IN')}` : '—'}
          </h2>
          <p className="text-[0.75rem] text-error font-medium">
            {expense.weighted_avg_expense_ratio}% TER vs {expense.comparison?.index_fund_avg ?? 0.1}% index
          </p>
        </div>
      </div>

      {/* Two column layout */}
      <div className="grid grid-cols-12 gap-10 mb-12 items-start">
        {/* LEFT: Fund-wise XIRR */}
        <section className="col-span-7 bg-surface-container-lowest border-[0.5px] border-outline-variant/20 rounded-lg">
          <div className="p-8">
            <h3 className="text-lg font-bold tracking-tight mb-8">Fund-wise XIRR</h3>
            <div className="space-y-6 mb-8">
              {xirrEntries.length === 0 ? (
                <p className="text-[0.875rem] text-on-surface-variant">No fund-wise XIRR data available.</p>
              ) : (
                xirrEntries.map(([fund, val]) => {
                  const barW     = val != null ? Math.max((Math.abs(val) / maxXirr) * 100, 2) : 0
                  const shortName = fund.length > 30 ? fund.slice(0, 30) + '…' : fund
                  return (
                    <div key={fund} className="space-y-2">
                      <div className="flex justify-between text-[0.75rem] font-semibold">
                        <span className="text-on-surface" title={fund}>{shortName}</span>
                        <span className={xirrValueColor(val)}>{val != null ? `${val}%` : 'N/A'}</span>
                      </div>
                      <div className="w-full bg-surface-container-low h-2 rounded-full overflow-hidden">
                        <div
                          className={`${xirrBarColor(val)} h-full rounded-full transition-all`}
                          style={{ width: `${barW}%` }}
                        />
                      </div>
                    </div>
                  )
                })
              )}

              {/* Divider */}
              <div className="h-[0.5px] bg-outline-variant/20" />

              {/* Benchmark row */}
              <div className="space-y-2">
                <div className="flex justify-between text-[0.75rem] font-bold">
                  <span className="text-on-surface uppercase tracking-wider">Nifty 50 Benchmark</span>
                  <span className="text-secondary">
                    {bench.nifty_gain_percent != null
                      ? `${bench.nifty_gain_percent}%`
                      : bench.category_avg_return != null
                      ? `${bench.category_avg_return}%`
                      : '—'}
                  </span>
                </div>
                <div className="w-full bg-surface-container-low h-3 rounded-full overflow-hidden">
                  <div className="bg-secondary h-full rounded-full" style={{ width: '85%' }} />
                </div>
              </div>
            </div>
          </div>
          <div className="bg-surface-container-low/40 p-5 border-t border-outline-variant/10 rounded-b-lg flex justify-between items-center">
            <span className="text-[0.6875rem] font-bold uppercase tracking-widest text-on-surface-variant">Performance Delta</span>
            <span className={`text-sm font-bold ${alphaColor}`}>
              Alpha vs Nifty 50: {alphaDisplay ?? '—'}
            </span>
          </div>
        </section>

        {/* RIGHT: Fund Overlap */}
        <section className="col-span-5 bg-surface-container-lowest border-[0.5px] border-outline-variant/20 rounded-lg">
          <div className="p-8">
            <h3 className="text-lg font-bold tracking-tight mb-8">Fund overlap</h3>
            {overlapPairs.length === 0 ? (
              <p className="text-[0.875rem] text-primary">No significant overlap detected.</p>
            ) : (
              <div className="space-y-10">
                {overlapPairs.map((pair, i) => {
                  const sev   = overlapSeverity(pair.overlap_percent)
                  const nameA = pair.fund_a.split(' ').slice(0, 3).join(' ')
                  const nameB = pair.fund_b.split(' ').slice(0, 3).join(' ')
                  return (
                    <div key={i} className={`relative pl-6 border-l ${sev.borderCls}`}>
                      <div className="flex justify-between items-start mb-3">
                        <div className="space-y-1 flex-1 min-w-0 pr-2">
                          <p className="text-[0.75rem] font-bold text-on-surface">{nameA} vs {nameB}</p>
                          <p className="text-[0.6875rem] text-on-surface-variant leading-relaxed">
                            {pair.common_stocks?.slice(0, 5).join(', ')}
                            {pair.common_stocks?.length > 5 ? ` +${pair.common_stocks.length - 5} more` : ''}
                          </p>
                        </div>
                        <span className={`${sev.badgeCls} px-2 py-0.5 rounded text-[0.625rem] font-extrabold flex-shrink-0`}>
                          {sev.label}
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
            <div className="mt-12 p-6 bg-surface-container rounded-lg border border-outline-variant/10">
              <div className="flex items-center space-x-4">
                <span className="material-symbols-outlined text-primary">info</span>
                <p className="text-[0.6875rem] text-on-surface-variant italic leading-normal">
                  High overlap reduces the benefit of diversification. You are essentially paying multiple fees for the same underlying stocks.
                </p>
              </div>
            </div>
          </div>
          <div className="bg-surface-container-low/40 p-5 border-t border-outline-variant/10 rounded-b-lg flex justify-between items-center">
            <span className="text-[0.6875rem] font-bold uppercase tracking-widest text-on-surface-variant">Portfolio Health</span>
            <span className="text-sm font-bold text-primary">
              Diversification score: {overlap.diversification_score ?? '—'}/100
            </span>
          </div>
        </section>
      </div>

      {/* AI Rebalancing Plan */}
      {(narrative || missedActions.length > 0) && (
        <div className="bg-surface-container-lowest border-[0.5px] border-outline-variant/20 rounded-lg">
          <div className="p-10">
            <div className="flex items-center space-x-3 mb-8">
              <span className="material-symbols-outlined text-primary bg-primary/10 p-2 rounded-lg">auto_awesome</span>
              <h3 className="text-xl font-bold tracking-tight">AI Rebalancing Plan</h3>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-12 mb-10">
              {narrative && (
                <div className="space-y-4">
                  <p className="text-sm text-on-surface-variant leading-relaxed">{narrative}</p>
                </div>
              )}
              {missedActions.length > 0 && (
                <div className="space-y-6">
                  {missedActions.slice(0, 3).map((item, i) => (
                    <div key={i} className="flex items-start space-x-5">
                      <div className="flex-shrink-0 w-8 h-8 rounded-full border-2 border-primary flex items-center justify-center text-primary font-bold text-sm">
                        {item.rank ?? i + 1}
                      </div>
                      <div className="pt-1">
                        <p className="text-sm font-bold text-on-surface mb-1">
                          {typeof item === 'string' ? item : item.action}
                        </p>
                        {item.expected_impact && (
                          <p className="text-[0.75rem] text-on-surface-variant">{item.expected_impact}</p>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="flex justify-end space-x-4 pt-6 border-t border-outline-variant/10">
              <button className="px-6 py-2.5 bg-surface-container-highest text-on-surface font-bold text-[0.6875rem] uppercase tracking-widest rounded transition-all hover:bg-surface-container-high">
                Export Detailed Report
              </button>
              <button className="px-8 py-2.5 bg-primary text-on-primary font-bold text-[0.6875rem] uppercase tracking-widest rounded transition-all hover:opacity-90">
                Execute Rebalance
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
