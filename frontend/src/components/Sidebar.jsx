const NAV_ITEMS = [
  { id: 'upload',      label: 'Upload statement',  icon: 'upload_file' },
  { id: 'processing',  label: 'Processing',         icon: 'sync' },
  { id: 'portfolio',   label: 'Portfolio X-Ray',    icon: 'analytics' },
  { id: 'comparison',  label: 'Fund Comparison',    icon: 'compare_arrows' },
  { id: 'tax',         label: 'Tax Wizard',          icon: 'account_balance_wallet' },
  { id: 'chat',        label: 'Ask FinSight',        icon: 'contact_support' },
]

export default function Sidebar({ view, setView, canNav, sessionId, onReset }) {
  return (
    <aside className="fixed left-0 top-0 h-screen w-[220px] bg-surface-container-low flex flex-col py-8 px-6 gap-2 z-50">
      <div className="mb-10">
        <h1 className="text-xl font-bold text-stone-900 tracking-tight">FinSight</h1>
        <p className="text-[0.6875rem] uppercase tracking-wider text-secondary font-semibold">Wealth Intelligence</p>
      </div>

      <nav className="flex flex-col gap-1 flex-1">
        {NAV_ITEMS.map(({ id, label, icon }) => {
          const active = view === id
          const disabled =
            id === 'processing'
              ? view !== 'processing'
              : !canNav && id !== 'upload'

          return (
            <button
              key={id}
              className={
                active
                  ? 'flex items-center gap-3 py-3 px-4 rounded bg-stone-200 text-[#00694c] border-l-4 border-[#00694c] cursor-pointer font-medium text-[0.875rem] tracking-tight w-full text-left transition-all active:scale-95'
                  : 'flex items-center gap-3 py-3 px-4 rounded text-stone-600 hover:text-stone-900 hover:bg-stone-100 transition-colors duration-200 cursor-pointer font-medium text-[0.875rem] tracking-tight w-full text-left disabled:opacity-35 disabled:cursor-default active:scale-95'
              }
              onClick={() => !disabled && setView(id)}
              disabled={disabled}
            >
              <span className="material-symbols-outlined text-[1.125rem]">{icon}</span>
              {label}
            </button>
          )
        })}
      </nav>

      <div className="flex flex-col gap-3 pt-4 border-t border-outline-variant/30">
        {sessionId && (
          <button
            className="w-full border border-outline-variant bg-transparent rounded-md py-2 text-xs text-on-surface-variant hover:bg-surface-container transition-colors cursor-pointer"
            onClick={onReset}
          >
            New analysis
          </button>
        )}
        <div className="text-[0.6875rem] text-on-surface-variant/50">v0.1.0</div>
      </div>
    </aside>
  )
}
