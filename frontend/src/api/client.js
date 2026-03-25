const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

/**
 * Upload a PDF file (and optional password) to start analysis.
 * Returns { session_id, intent, status, poll_url, message }
 */
export async function uploadFile(file, password = null) {
  const form = new FormData()
  form.append('file', file)
  if (password) form.append('password', password)

  const res = await fetch(`${BASE_URL}/upload`, {
    method: 'POST',
    body: form,
  })

  const data = await res.json()
  if (!res.ok && res.status !== 202) {
    throw new Error(data.detail || 'Upload failed')
  }
  return data
}

/**
 * Poll session status.
 * Returns { session_id, status, intent, analysis?, metadata? }
 */
export async function getSession(sessionId) {
  const res = await fetch(`${BASE_URL}/session/${sessionId}`)
  const data = await res.json()
  if (!res.ok) {
    throw new Error(data.detail || 'Session fetch failed')
  }
  return data
}

/**
 * Re-run the hypothetical simulator with a new amount (and optional start_date).
 * Returns { session_id, amount, hypothetical, status }
 */
export async function simulateFunds(sessionId, amount, startDate = null) {
  const body = { amount }
  if (startDate) body.start_date = startDate

  const res = await fetch(`${BASE_URL}/simulate/${sessionId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

  const data = await res.json()
  if (!res.ok) {
    throw new Error(data.detail || 'Simulation request failed')
  }
  return data
}

/**
 * Send a follow-up chat message.
 * Returns { session_id, response, turn }
 */
export async function sendChat(sessionId, message) {
  const res = await fetch(`${BASE_URL}/chat/${sessionId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })

  const data = await res.json()
  if (!res.ok) {
    throw new Error(data.detail || 'Chat request failed')
  }
  return data
}
