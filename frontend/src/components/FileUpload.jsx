import { useState, useRef } from 'react'
import { uploadFile } from '../api/client'

export default function FileUpload({ onSessionCreated }) {
  const [file, setFile]         = useState(null)
  const [password, setPassword] = useState('')
  const [dragging, setDragging] = useState(false)
  const [loading, setLoading]   = useState(false)
  const [error, setError]       = useState(null)
  const inputRef = useRef(null)

  function handleDrop(e) {
    e.preventDefault()
    setDragging(false)
    const dropped = e.dataTransfer.files[0]
    if (dropped && dropped.type === 'application/pdf') {
      setFile(dropped)
      setError(null)
    } else {
      setError('Please drop a PDF file.')
    }
  }

  function handleFileChange(e) {
    const selected = e.target.files[0]
    if (selected) {
      setFile(selected)
      setError(null)
    }
  }

  async function handleSubmit(e) {
    e.preventDefault()
    if (!file) {
      setError('Please select a CAMS/KFintech PDF statement.')
      return
    }
    setLoading(true)
    setError(null)
    try {
      const result = await uploadFile(file, password || null)
      onSessionCreated(result.session_id, result.intent)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-4xl mx-auto mt-12">
      <form onSubmit={handleSubmit}>
        <section className="space-y-8">
          {/* Large Dashed Upload Zone */}
          <div
            className={`bg-surface-container-lowest rounded-xl p-16 flex flex-col items-center justify-center border-2 border-dashed transition-all group cursor-pointer ${
              dragging
                ? 'border-primary bg-surface-container-low'
                : file
                ? 'border-primary bg-surface-container-low'
                : 'border-outline-variant hover:bg-surface-container-low'
            }`}
            onClick={() => inputRef.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
          >
            <input
              ref={inputRef}
              type="file"
              accept=".pdf"
              className="hidden"
              onChange={handleFileChange}
            />

            {file ? (
              <>
                <div className="w-16 h-16 rounded-full bg-primary/10 flex items-center justify-center text-primary mb-6">
                  <span className="material-symbols-outlined text-4xl">description</span>
                </div>
                <h3 className="text-xl font-bold text-on-surface mb-2">{file.name}</h3>
                <p className="text-on-surface-variant text-[0.875rem] mb-8">
                  {(file.size / 1024).toFixed(1)} KB · PDF ready to analyse
                </p>
                <button
                  type="button"
                  className="px-8 py-3 rounded-md border-2 border-outline-variant text-primary font-bold text-[0.875rem] tracking-tight hover:bg-surface-container transition-all"
                  onClick={(e) => { e.stopPropagation(); setFile(null) }}
                >
                  Remove file
                </button>
              </>
            ) : (
              <>
                <div className="w-16 h-16 rounded-full bg-primary-container/10 flex items-center justify-center text-primary mb-6 group-hover:scale-110 transition-transform">
                  <span className="material-symbols-outlined text-4xl">upload</span>
                </div>
                <h3 className="text-xl font-bold text-on-surface mb-2">Drop your CAMS statement here</h3>
                <p className="text-on-surface-variant text-[0.875rem] mb-8">PDF format · CAMS, KFintech, or Form 16 supported</p>
                <button
                  type="button"
                  className="px-8 py-3 rounded-md border-2 border-outline-variant text-primary font-bold text-[0.875rem] tracking-tight hover:bg-primary hover:text-on-primary transition-all"
                  onClick={(e) => { e.stopPropagation(); inputRef.current?.click() }}
                >
                  Choose file
                </button>
              </>
            )}
          </div>

          {/* Password and CTA Area */}
          <div className="max-w-2xl mx-auto space-y-6">
            <div className="flex flex-col gap-2">
              <div className="flex justify-between items-end">
                <label className="text-[0.6875rem] uppercase tracking-wider font-bold text-on-surface-variant">
                  PDF Password
                </label>
                <span className="text-[0.75rem] text-stone-400 font-medium">
                  (CAMS statements use your PAN as password)
                </span>
              </div>
              <input
                type="password"
                placeholder="Enter password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full bg-surface-container-lowest border border-outline-variant rounded-md px-4 py-3 focus:ring-1 focus:ring-primary focus:border-primary outline-none text-on-surface transition-all"
              />
            </div>

            {error && (
              <div className="px-4 py-3 rounded-md bg-error-container text-on-error-container text-[0.875rem]">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading || !file}
              className="w-full bg-[#1D9E75] text-white py-5 rounded-md font-bold text-lg flex items-center justify-center gap-2 hover:bg-primary transition-colors active:scale-[0.99] disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {loading ? 'Uploading...' : 'Analyse Portfolio'}
              {!loading && <span className="material-symbols-outlined">arrow_forward</span>}
            </button>
          </div>
        </section>
      </form>

      {/* Feature Analysis Cards */}
      <section className="mt-24">
        <div className="mb-10 text-center">
          <h4 className="text-[0.6875rem] uppercase tracking-[0.2em] font-extrabold text-primary mb-2">
            Detailed Insights
          </h4>
          <h2 className="text-3xl font-bold text-on-surface tracking-tight">What we'll analyse</h2>
        </div>
        <div
          className="grid grid-cols-1 md:grid-cols-2 gap-px bg-outline-variant/20 rounded-xl overflow-hidden"
          style={{ border: '0.5px solid rgba(188, 202, 193, 0.2)' }}
        >
          {[
            {
              icon: 'trending_up',
              title: 'True XIRR',
              desc: 'The real return on your investments, accounting for irregular cash flows and dividend reinvestments.',
            },
            {
              icon: 'layers',
              title: 'Fund overlap',
              desc: "See if you're double-invested across different funds with the same underlying stock holdings.",
            },
            {
              icon: 'money_off',
              title: 'Expense drag',
              desc: 'Identify the silent wealth killer: the impact of recurring expense ratios on your long-term corpus.',
            },
            {
              icon: 'balance',
              title: 'Rebalancing plan',
              desc: 'Data-driven smart adjustments to align your current asset allocation back to your specific goals.',
            },
          ].map((f) => (
            <div key={f.title} className="bg-surface-container-lowest p-8 flex flex-col gap-3">
              <div className="flex items-center gap-4">
                <div className="p-2 bg-primary/5 text-primary rounded">
                  <span className="material-symbols-outlined">{f.icon}</span>
                </div>
                <h5 className="font-bold text-on-surface">{f.title}</h5>
              </div>
              <p className="text-on-surface-variant text-[0.875rem] leading-relaxed pl-12">{f.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Trust Banner */}
      <footer className="mt-20 flex flex-col items-center gap-4 opacity-60 pb-4">
        <div className="flex gap-8">
          {[
            { icon: 'encrypted',      label: 'Bank-grade encryption' },
            { icon: 'visibility_off', label: 'Privacy focused' },
            { icon: 'security',       label: 'SEBI compliant' },
          ].map((item) => (
            <div key={item.label} className="flex items-center gap-2">
              <span className="material-symbols-outlined text-stone-400">{item.icon}</span>
              <span className="text-[0.75rem] font-medium">{item.label}</span>
            </div>
          ))}
        </div>
      </footer>
    </div>
  )
}
