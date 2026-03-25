export default function TaxSummary({ analysis }) {
  const tax     = analysis?.tax_comparison || {}
  const deds    = analysis?.deductions     || {}
  const insight = analysis?.insight        || {}

  const missed    = deds.missed_deductions || []
  const claimed   = deds.claimed_deductions || {}
  const narrative = insight.narrative || ''

  const isNewRecommended = tax.recommended_regime === 'new'
  const isOldRecommended = tax.recommended_regime === 'old'

  const totalClaimed = Object.values(claimed).reduce((s, v) => s + Number(v), 0)
  const taxableIncome = tax.gross_income != null
    ? Math.max(0, tax.gross_income - totalClaimed)
    : null

  return (
    <div className="mt-8 pb-12">
      {/* Top Section: Regime Comparison */}
      <section className="grid grid-cols-1 md:grid-cols-2 gap-8 mb-12">
        {/* Old Tax Regime */}
        <div className="bg-surface-container-lowest border border-outline-variant/30 p-8 rounded-lg flex flex-col justify-between h-64">
          <div>
            <span className="font-medium text-[0.6875rem] tracking-[0.05em] uppercase text-on-surface-variant">Old tax regime</span>
            <h3 className="mt-8 font-medium text-[3.5rem] tracking-[-0.02em] text-on-surface">
              {tax.old_regime_tax != null ? `₹${tax.old_regime_tax.toLocaleString('en-IN')}` : '—'}
            </h3>
          </div>
          <p className="text-on-surface-variant text-sm flex items-center">
            <span className="material-symbols-outlined text-sm mr-2">info</span>
            With current deductions
          </p>
        </div>

        {/* New Tax Regime */}
        <div className={`p-8 rounded-lg flex flex-col justify-between h-64 ${
          isNewRecommended
            ? 'bg-[#f0f9f6] border-2 border-[#1D9E75]'
            : 'bg-surface-container-lowest border border-outline-variant/30'
        }`}>
          <div>
            <div className="flex justify-between items-start">
              <span className={`font-medium text-[0.6875rem] tracking-[0.05em] uppercase ${isNewRecommended ? 'text-[#1D9E75]' : 'text-on-surface-variant'}`}>
                New tax regime
              </span>
              {isNewRecommended && (
                <span className="px-3 py-1 bg-[#1D9E75] text-white text-[0.65rem] font-black rounded-full uppercase tracking-widest">
                  Recommended
                </span>
              )}
            </div>
            <h3 className={`mt-8 font-bold text-[3.5rem] tracking-[-0.02em] ${isNewRecommended ? 'text-[#1D9E75]' : 'text-on-surface'}`}>
              {tax.new_regime_tax != null ? `₹${tax.new_regime_tax.toLocaleString('en-IN')}` : '—'}
            </h3>
          </div>
          {tax.savings_from_switch > 0 && (
            <p className={`font-semibold text-sm flex items-center ${isNewRecommended ? 'text-[#1D9E75]' : 'text-primary'}`}>
              <span className="material-symbols-outlined text-sm mr-2" style={{ fontVariationSettings: "'FILL' 1" }}>stars</span>
              Save ₹{tax.savings_from_switch.toLocaleString('en-IN')} vs old regime
            </p>
          )}
        </div>
      </section>

      {/* Bottom Section: Two Column Layout */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-12">
        {/* Left: Current Deductions */}
        <div className="bg-surface-container-lowest border border-outline-variant/10 p-10 rounded-lg">
          <h4 className="font-semibold text-lg mb-8 tracking-tight">Your current deductions</h4>
          <div className="space-y-6">
            {tax.gross_income != null && (
              <div className="flex justify-between items-center text-sm">
                <span className="text-on-surface-variant">Gross income</span>
                <span className="font-medium">₹{tax.gross_income.toLocaleString('en-IN')}</span>
              </div>
            )}

            {Object.entries(claimed).length > 0 ? (
              Object.entries(claimed).map(([section, amount]) => (
                <div key={section} className="flex justify-between items-center text-sm">
                  <span className="text-on-surface-variant">{section}</span>
                  <span className="font-medium text-error">₹{Number(amount).toLocaleString('en-IN')}</span>
                </div>
              ))
            ) : (
              tax.gross_income == null && (
                <p className="text-[0.875rem] text-on-surface-variant">No deduction data available.</p>
              )
            )}

            {taxableIncome != null && (
              <div className="pt-6 mt-6 border-t border-surface-container-high flex justify-between items-center">
                <span className="font-bold uppercase text-[0.6875rem] tracking-wider text-on-surface-variant">Taxable income</span>
                <span className="text-xl font-black">₹{taxableIncome.toLocaleString('en-IN')}</span>
              </div>
            )}
          </div>
        </div>

        {/* Right: Missed Deductions */}
        <div className="bg-surface-container-lowest border border-outline-variant/10 p-10 rounded-lg">
          <h4 className="font-semibold text-lg mb-8 tracking-tight">Deductions you're missing</h4>
          {missed.length === 0 ? (
            <p className="text-[0.875rem] text-on-surface-variant">No missed deductions identified.</p>
          ) : (
            <>
              <div className="space-y-4">
                {missed
                  .sort((a, b) => b.potential_saving - a.potential_saving)
                  .map((ded, i) => (
                    <div
                      key={i}
                      className="flex items-center justify-between group cursor-pointer hover:bg-surface-container-low p-2 -mx-2 rounded transition-colors"
                    >
                      <div className="flex items-center space-x-4">
                        <span className="bg-surface-container-high px-2 py-1 rounded text-[0.6rem] font-bold text-on-surface-variant uppercase tracking-tighter flex-shrink-0">
                          {ded.section}
                        </span>
                        <div>
                          <p className="text-sm font-medium">{ded.action || ded.section}</p>
                          <p className="text-[0.65rem] text-on-surface-variant uppercase tracking-wide">Investment gap identified</p>
                        </div>
                      </div>
                      <span className="text-[#1D9E75] font-bold flex-shrink-0 ml-2">
                        -₹{Number(ded.potential_saving).toLocaleString('en-IN')}
                      </span>
                    </div>
                  ))}
              </div>

              {deds.total_potential_additional_savings > 0 && (
                <div className="pt-8 mt-6 border-t border-surface-container-high text-right">
                  <p className="text-[0.65rem] text-on-surface-variant font-bold uppercase tracking-[0.1em] mb-1">
                    Guaranteed additional savings
                  </p>
                  <span className="text-2xl font-black text-[#1D9E75]">
                    ₹{deds.total_potential_additional_savings.toLocaleString('en-IN')}
                    <span className="text-sm font-medium">/yr</span>
                  </span>
                </div>
              )}
            </>
          )}
        </div>
      </section>

      {/* AI Tax Advice */}
      {narrative && (
        <section className="mt-12 bg-surface-container-lowest border border-outline-variant/10 p-10 rounded-lg">
          <div className="flex items-center space-x-3 mb-6">
            <span className="material-symbols-outlined text-primary bg-primary/10 p-2 rounded-lg">auto_awesome</span>
            <h4 className="font-semibold text-lg tracking-tight">AI Tax Advice</h4>
          </div>
          <p className="text-sm text-on-surface-variant leading-relaxed whitespace-pre-line">{narrative}</p>
        </section>
      )}

      {/* Footer Actions */}
      <footer className="mt-16 flex justify-between items-center border-t border-outline-variant/10 pt-8">
        <div className="flex space-x-4">
          <button className="px-6 py-2 border border-outline-variant rounded-md text-sm font-semibold hover:bg-surface-container-low transition-colors">
            Download Report
          </button>
          <button className="px-6 py-2 border border-outline-variant rounded-md text-sm font-semibold hover:bg-surface-container-low transition-colors">
            Email CA
          </button>
        </div>
        <button className="bg-[#00694c] text-white px-10 py-3 rounded-md font-bold text-sm tracking-wide hover:opacity-90 transition-opacity">
          Switch to New Regime Now
        </button>
      </footer>
    </div>
  )
}
