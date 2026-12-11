import { useEffect, useState } from 'react'

type Health = { chat_model: string; ollama: { reachable: boolean; models?: string[] } }

export default function AdminPage() {
  const [health, setHealth] = useState<Health | null>(null)
  useEffect(() => {
    fetch('/api/health').then((r) => r.json()).then(setHealth).catch(() => setHealth(null))
  }, [])

  return (
    <section className="admin">
      <h1>Customer Insights</h1>
      <p className="muted">Dashboard coming soon: KPIs, top destinations, intents, information gaps, demand vs supply, leads.</p>
      <h2>System status</h2>
      {health ? (
        <p>
          Model <code>{health.chat_model}</code> ·{' '}
          Ollama {health.ollama.reachable ? 'connected' : 'not reachable'}
        </p>
      ) : (
        <p className="muted">Backend not reachable.</p>
      )}
    </section>
  )
}
