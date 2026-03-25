import { useEffect, useRef, useState } from 'react'
import { getSession } from '../api/client'

const STEPS = [
  { key: 'parse',      label: 'PDF Parsed',           sub: 'Extracting transactions from statement' },
  { key: 'xirr',      label: 'XIRR Computed',          sub: 'Fund-wise returns calculated' },
  { key: 'overlap',   label: 'Overlap Detection',      sub: 'Fetching AMFI holdings data' },
  { key: 'benchmark', label: 'Benchmark Comparison',   sub: 'Nifty 50 and category average' },
  { key: 'expense',   label: 'Expense Drag',           sub: 'Computing annual fee impact' },
  { key: 'insight',   label: 'AI Insight Generation',  sub: 'Analyst + Narrator calls via Groq' },
]

export default function ProcessingView({ sessionId, intent, onComplete }) {
  const intervalRef  = useRef(null)
  const stepTimerRef = useRef(null)
  const [activeStep, setActiveStep] = useState(0)

  useEffect(() => {
    // Advance steps every ~2s for visual feedback
    stepTimerRef.current = setInterval(() => {
      setActiveStep((prev) => Math.min(prev + 1, STEPS.length - 1))
    }, 2000)

    intervalRef.current = setInterval(async () => {
      try {
        const data = await getSession(sessionId)
        if (data.status === 'success' || data.status === 'error') {
          clearInterval(intervalRef.current)
          clearInterval(stepTimerRef.current)
          onComplete(data)
        }
      } catch (err) {
        console.error('Poll error:', err)
      }
    }, 2000)

    return () => {
      clearInterval(intervalRef.current)
      clearInterval(stepTimerRef.current)
    }
  }, [sessionId, onComplete])

  return (
    <div className="max-w-3xl mx-auto mt-12">
      {/* Analysis Progress Card */}
      <div className="bg-surface-container-lowest border border-outline-variant/10 rounded-xl overflow-hidden mb-6">
        <div className="px-8 py-6 border-b border-surface-container">
          <h3 className="text-lg font-semibold text-on-surface">Analysing your portfolio...</h3>
        </div>
        <div className="px-8 py-4">
          {STEPS.map((step, i) => {
            const done   = i < activeStep
            const active = i === activeStep
            const isLast = i === STEPS.length - 1

            return (
              <div
                key={step.key}
                className={`flex items-center py-5 gap-6 ${
                  active
                    ? 'bg-surface-container-low/50 -mx-8 px-8 border-y border-outline-variant/5'
                    : !done && !active && isLast
                    ? 'opacity-40'
                    : !done && !active
                    ? 'opacity-60'
                    : ''
                }`}
              >
                {/* Status circle */}
                <div className={`flex-shrink-0 flex items-center justify-center w-8 h-8 rounded-full font-bold text-[0.75rem] ${
                  done   ? 'bg-primary/10 text-primary'
                  : active ? 'bg-blue-100 text-blue-600'
                  : 'bg-surface-container-high text-on-surface-variant'
                }`}>
                  {done
                    ? <span className="material-symbols-outlined text-[20px]" style={{ fontVariationSettings: "'FILL' 1" }}>check_circle</span>
                    : active
                    ? <span className="material-symbols-outlined text-[20px] animate-pulse">more_horiz</span>
                    : i + 1
                  }
                </div>

                {/* Label + sub */}
                <div className="flex-grow">
                  <p className={`text-[0.9375rem] text-on-surface ${active ? 'font-bold' : 'font-medium'}`}>{step.label}</p>
                  <p className="text-[0.8125rem] text-on-surface-variant/80">{step.sub}</p>
                </div>

                {/* Timing indicator */}
                <div>
                  {done && (
                    <div className="text-[0.75rem] font-mono text-on-surface-variant/60 bg-surface-container-low px-2 py-0.5 rounded uppercase">done</div>
                  )}
                  {active && (
                    <span className="text-[0.6875rem] font-bold text-blue-600 uppercase tracking-widest animate-pulse">running</span>
                  )}
                  {!done && !active && (
                    <span className="text-on-surface-variant/40">—</span>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      <div className="text-center mb-16">
        <p className="text-[0.75rem] font-medium text-on-surface-variant/50 tracking-wide uppercase">
          Steps 3–5 run in parallel · typically under 12 seconds
        </p>
      </div>

      {/* Contextual Bento Section */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-surface-container-low p-6 rounded-lg border border-outline-variant/5">
          <div className="flex items-center gap-3 mb-4">
            <span className="material-symbols-outlined text-primary">security</span>
            <h4 className="text-xs font-bold uppercase tracking-widest text-on-surface-variant">Secure Vault</h4>
          </div>
          <p className="text-sm text-on-surface-variant leading-relaxed">
            Your statements are processed in memory and never stored on disk. Data is discarded immediately after analysis.
          </p>
        </div>
        <div className="bg-primary/5 p-6 rounded-lg border border-primary/10">
          <div className="flex items-center gap-3 mb-4">
            <span className="material-symbols-outlined text-primary">bolt</span>
            <h4 className="text-xs font-bold uppercase tracking-widest text-primary">Groq Enabled</h4>
          </div>
          <p className="text-sm text-on-surface-variant leading-relaxed">
            LPU-powered inference ensures your insights are generated in near real-time, matching our high-frequency data pipeline.
          </p>
        </div>
      </div>

      {/* Mobile floating action button */}
      <div className="md:hidden fixed bottom-6 right-6 z-50">
        <button className="bg-primary text-on-primary w-14 h-14 rounded-full shadow-lg flex items-center justify-center">
          <span className="material-symbols-outlined">sync</span>
        </button>
      </div>
    </div>
  )
}
