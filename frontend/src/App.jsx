import { useState, useCallback } from 'react'
import Sidebar from './components/Sidebar'
import FileUpload from './components/FileUpload'
import ProcessingView from './components/ProcessingView'
import PortfolioDashboard from './components/PortfolioDashboard'
import TaxSummary from './components/TaxSummary'
import ChatInterface from './components/ChatInterface'
import FundComparison from './components/FundComparison'
import './App.css'

const PAGE_META = {
  upload:     { title: 'Upload your statement',  sub: 'CAMS / KFintech PDF or Form 16' },
  processing: { title: 'Analysing...',            sub: 'Processing your portfolio' },
  portfolio:  { title: 'Portfolio X-Ray',         sub: null },
  comparison: { title: 'Fund Comparison',         sub: 'NAV history · hypothetical returns · peer ranking' },
  tax:        { title: 'Tax Wizard',              sub: 'Old vs New Regime Analysis' },
  chat:       { title: 'Ask FinSight',            sub: 'Follow-up questions about your analysis' },
}

function getStatus(view) {
  if (view === 'upload')     return { label: 'Ready',      cls: 'bg-secondary-container text-on-secondary-container' }
  if (view === 'processing') return { label: 'Processing', cls: 'bg-[#FAEEDA] text-[#633806]' }
  return                            { label: 'Complete',   cls: 'bg-[#bdead3] text-[#00513a]' }
}

export default function App() {
  const [view, setView]               = useState('upload')
  const [sessionId, setSessionId]     = useState(null)
  const [intent, setIntent]           = useState(null)
  const [sessionData, setSessionData] = useState(null)

  function handleSessionCreated(sid, detectedIntent) {
    setSessionId(sid)
    setIntent(detectedIntent)
    setView('processing')
  }

  const handleComplete = useCallback((data) => {
    setSessionData(data)
    const det = data.intent || intent
    if (det === 'portfolio_xray') setView('portfolio')
    else if (det === 'tax_wizard') setView('tax')
    else setView('portfolio')
  }, [intent])

  function handleReset() {
    setView('upload')
    setSessionId(null)
    setIntent(null)
    setSessionData(null)
  }

  const analysis  = sessionData?.analysis
  const portfolio = analysis?.portfolio || analysis
  const tax       = analysis?.tax       || analysis

  const canNav       = view !== 'upload' && view !== 'processing'
  const hasComparison = portfolio?.comparison?.status === 'success'
  const hasPortfolio = portfolio && (portfolio.xirr || portfolio.parse)
  const hasTax       = tax && (tax.tax_comparison || tax.deductions)

  const meta   = PAGE_META[view] || PAGE_META.upload
  const status = getStatus(view)

  const pageSub = view === 'portfolio'
    ? (sessionData?.metadata?.filename || 'CAMS Statement')
    : meta.sub

  return (
    <div className="bg-background text-on-surface antialiased">
      <Sidebar
        view={view}
        setView={setView}
        canNav={canNav}
        sessionId={sessionId}
        onReset={handleReset}
      />

      {/* TopAppBar */}
      <header className="fixed top-0 right-0 left-[220px] h-20 bg-[#f9f9f7] flex justify-between items-center px-12 border-b border-stone-200/20 z-40">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-on-surface">{meta.title}</h2>
          {pageSub && (
            <p className="text-[0.875rem] text-on-surface-variant">{pageSub}</p>
          )}
        </div>
        <span className={`px-3 py-1 rounded-full text-[0.6875rem] font-bold uppercase tracking-wider ${status.cls}`}>
          {status.label}
        </span>
      </header>

      {/* Main Canvas */}
      <main className="ml-[220px] pt-20 min-h-screen px-12 pb-20">
        {view === 'upload' && (
          <FileUpload onSessionCreated={handleSessionCreated} />
        )}

        {view === 'processing' && (
          <ProcessingView
            sessionId={sessionId}
            intent={intent}
            onComplete={handleComplete}
          />
        )}

        {view === 'portfolio' && (
          hasPortfolio
            ? <PortfolioDashboard analysis={portfolio} />
            : <EmptyState message="No portfolio data available." />
        )}

        {view === 'comparison' && (
          hasComparison
            ? <FundComparison analysis={portfolio} sessionId={sessionId} />
            : <EmptyState message="Upload a statement to see fund comparison." />
        )}

        {view === 'tax' && (
          hasTax
            ? <TaxSummary analysis={tax} />
            : <EmptyState message="No tax analysis available." />
        )}

        {view === 'chat' && (
          sessionId
            ? <ChatInterface sessionId={sessionId} />
            : <EmptyState message="Upload a statement first to start chatting." />
        )}
      </main>
    </div>
  )
}

function EmptyState({ message }) {
  return (
    <div className="flex flex-col items-center justify-center py-20 gap-4">
      <svg width="40" height="40" viewBox="0 0 40 40" fill="none" stroke="#3d4943" strokeWidth="1.5">
        <rect x="8" y="6" width="24" height="28" rx="3" />
        <line x1="14" y1="14" x2="26" y2="14" />
        <line x1="14" y1="20" x2="26" y2="20" />
        <line x1="14" y1="26" x2="20" y2="26" />
      </svg>
      <p className="text-on-surface-variant text-[0.875rem]">{message}</p>
    </div>
  )
}
