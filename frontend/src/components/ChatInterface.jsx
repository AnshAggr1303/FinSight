import { useState, useRef, useEffect } from 'react'
import { sendChat } from '../api/client'

const SUGGESTION_CHIPS = [
  'Why is my XIRR lower than expected?',
  'How much do index funds save in fees?',
  'Should I invest in NPS?',
  'What is my diversification score?',
  'Which fund should I exit first?',
  'How do I reduce my tax liability?',
]

export default function ChatInterface({ sessionId }) {
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content: "Hi! I'm FinSight, your AI finance mentor. I've analysed your portfolio and I'm ready to answer your questions. Ask me anything about your investments, tax planning, or rebalancing strategy.",
    },
  ])
  const [input, setInput]     = useState('')
  const [loading, setLoading] = useState(false)
  const bottomRef = useRef(null)
  const inputRef  = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  async function sendMessage(text) {
    const msg = text.trim()
    if (!msg || loading) return

    setMessages((prev) => [...prev, { role: 'user', content: msg }])
    setInput('')
    setLoading(true)

    try {
      const result = await sendChat(sessionId, msg)
      setMessages((prev) => [...prev, { role: 'assistant', content: result.response }])
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: `Sorry, I couldn't process that. ${err.message}` },
      ])
    } finally {
      setLoading(false)
      inputRef.current?.focus()
    }
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage(input)
    }
  }

  const hasOnlyWelcome = messages.length <= 1

  return (
    <div className="max-w-3xl mx-auto mt-12">
      {/* Chat header */}
      <div className="mb-6">
        <h4 className="text-[0.6875rem] uppercase tracking-[0.2em] font-extrabold text-primary mb-1">AI Mentor</h4>
        <h2 className="text-3xl font-bold text-on-surface tracking-tight">Ask FinSight</h2>
      </div>

      {/* Message thread */}
      <div className="bg-surface-container-lowest border border-outline-variant/10 rounded-xl overflow-hidden mb-4">
        <div className="px-8 py-6 border-b border-surface-container flex items-center justify-between">
          <div className="flex items-center gap-3">
            {/* Initials avatar */}
            <div className="w-8 h-8 rounded-full bg-primary/10 flex items-center justify-center">
              <span className="text-[0.6875rem] font-bold text-primary">FS</span>
            </div>
            <div>
              <p className="text-[0.875rem] font-bold text-on-surface">FinSight AI</p>
              <p className="text-[0.6875rem] text-on-surface-variant">Powered by Groq · Llama 3.3 70B</p>
            </div>
          </div>
          <div className="flex items-center gap-2 bg-primary/5 px-3 py-1 rounded-full">
            <span className="w-1.5 h-1.5 rounded-full bg-primary animate-pulse" />
            <span className="text-[0.6875rem] font-bold text-primary uppercase tracking-tighter">Online</span>
          </div>
        </div>

        {/* Messages */}
        <div className="px-8 py-6 space-y-6 max-h-[420px] overflow-y-auto">
          {messages.map((msg, i) => (
            <MessageBubble key={i} message={msg} />
          ))}
          {loading && <TypingIndicator />}
          <div ref={bottomRef} />
        </div>

        {/* Suggestion chips — only shown before first user message */}
        {hasOnlyWelcome && (
          <div className="px-8 pb-6 flex flex-wrap gap-2">
            {SUGGESTION_CHIPS.map((chip) => (
              <button
                key={chip}
                className="border border-outline-variant rounded-full px-4 py-1.5 text-[0.75rem] text-on-surface-variant bg-surface-container-lowest hover:bg-surface-container-low hover:text-on-surface transition-colors cursor-pointer disabled:opacity-50"
                onClick={() => sendMessage(chip)}
                disabled={loading}
              >
                {chip}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Input row */}
      <div className="bg-surface-container-lowest border border-outline-variant/10 rounded-xl px-6 py-4 flex gap-4 items-end">
        <textarea
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask a follow-up question..."
          rows={1}
          disabled={loading}
          className="flex-1 bg-surface-container-low border border-outline-variant/20 rounded-md px-4 py-3 text-[0.875rem] text-on-surface placeholder:text-on-surface-variant/50 resize-none outline-none focus:ring-1 focus:ring-primary focus:border-primary transition-all max-h-[120px] overflow-auto font-[Inter] leading-relaxed disabled:opacity-60"
        />
        <button
          onClick={() => sendMessage(input)}
          disabled={loading || !input.trim()}
          className="bg-primary text-on-primary px-6 py-3 rounded-md font-bold text-[0.875rem] flex items-center gap-2 hover:opacity-90 transition-opacity active:scale-[0.99] disabled:opacity-45 disabled:cursor-not-allowed flex-shrink-0"
        >
          {loading ? 'Sending...' : 'Send'}
          {!loading && <span className="material-symbols-outlined text-[18px]">send</span>}
        </button>
      </div>

      {/* Footer hint */}
      <p className="mt-4 text-center text-[0.6875rem] text-on-surface-variant/40 uppercase tracking-wider">
        Press Enter to send · Shift+Enter for new line
      </p>
    </div>
  )
}

function MessageBubble({ message }) {
  const isUser = message.role === 'user'
  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
      {!isUser && (
        <div className="w-6 h-6 rounded-full bg-primary/10 flex items-center justify-center mr-3 flex-shrink-0 mt-1">
          <span className="text-[0.5rem] font-bold text-primary">FS</span>
        </div>
      )}
      <div className={`max-w-[80%] px-4 py-3 rounded-xl text-[0.875rem] leading-relaxed whitespace-pre-wrap ${
        isUser
          ? 'bg-primary text-on-primary rounded-br-sm'
          : 'bg-surface-container text-on-surface rounded-bl-sm'
      }`}>
        {message.content}
      </div>
    </div>
  )
}

function TypingIndicator() {
  return (
    <div className="flex justify-start">
      <div className="w-6 h-6 rounded-full bg-primary/10 flex items-center justify-center mr-3 flex-shrink-0 mt-1">
        <span className="text-[0.5rem] font-bold text-primary">FS</span>
      </div>
      <div className="bg-surface-container px-5 py-4 rounded-xl rounded-bl-sm flex gap-1.5 items-center">
        {[0, 200, 400].map((delay) => (
          <span
            key={delay}
            className="w-1.5 h-1.5 rounded-full bg-on-surface-variant animate-bounce"
            style={{ animationDelay: `${delay}ms` }}
          />
        ))}
      </div>
    </div>
  )
}
