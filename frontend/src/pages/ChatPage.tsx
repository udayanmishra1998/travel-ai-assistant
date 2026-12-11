import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import LeadForm, { type Prefill } from '../components/LeadForm'

type Package = {
  id: string
  name: string
  destination: string
  nights: number
  days: number
  trip_type: string
  price: number
  flights: string
  visa: string
  best_season: string
  inclusions: string[]
  image: string
}
type Source = { source: string; title: string; category: string }
type Handover = { reason: string; message: string; prefill?: Prefill }
type Msg = {
  role: 'user' | 'assistant'
  content: string
  id?: number
  packages?: Package[]
  sources?: Source[]
  handover?: Handover | null
  lead?: 'open' | 'done' | 'dismissed'
  feedback?: number
  local?: boolean // UI-only message, not sent to the model
}

const STARTERS = [
  'Honeymoon under ₹1 lakh in May',
  'Family trip to Dubai, budget ₹80k',
  'Compare Bali and Thailand',
  'What documents do I need for a Schengen visa?',
  'What is your cancellation policy?',
]

const inr = (n: number) => '₹' + n.toLocaleString('en-IN')

function PackageCard({ p }: { p: Package }) {
  return (
    <article className="pkg">
      <img src={p.image} alt={p.destination} loading="lazy" />
      <div className="pkg-body">
        <div className="pkg-type">{p.trip_type}</div>
        <h3>{p.name}</h3>
        <div className="pkg-meta">
          {p.nights}N / {p.days}D · Best {p.best_season}
        </div>
        <ul>
          {p.inclusions.slice(0, 3).map((i) => (
            <li key={i}>{i}</li>
          ))}
        </ul>
        <div className="pkg-foot">
          <span className="pkg-price">
            {inr(p.price)} <small>per person, twin</small>
          </span>
          <span className="pkg-flags">Flights: {p.flights}</span>
        </div>
      </div>
    </article>
  )
}

export default function ChatPage() {
  const [conversationId, setConversationId] = useState(() => crypto.randomUUID())
  const [messages, setMessages] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)

  const update = (i: number, patch: Partial<Msg>) => setMessages((ms) => ms.map((m, j) => (j === i ? { ...m, ...patch } : m)))
  const leadDone = messages.some((m) => m.lead === 'done')

  function openConsultant() {
    setMessages((ms) => [
      ...ms,
      {
        role: 'assistant',
        local: true,
        content: "Happy to connect you with a travel consultant. Share your details and we'll call you back.",
        handover: { reason: 'customer_request', message: 'Usually within 2 working hours.' },
        lead: 'open',
      },
    ])
  }

  async function sendFeedback(i: number, m: Msg, value: number) {
    const v = m.feedback === value ? 0 : value
    update(i, { feedback: v })
    if (m.id) {
      await fetch(`/api/messages/${m.id}/feedback`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ value: v }),
      }).catch(() => {})
    }
  }

  function newChat() {
    setMessages([])
    setConversationId(crypto.randomUUID())
  }

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  async function send(text: string) {
    text = text.trim()
    if (!text || loading) return
    const next: Msg[] = [...messages, { role: 'user', content: text }]
    setMessages(next)
    setInput('')
    setLoading(true)
    try {
      const r = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          conversation_id: conversationId,
          messages: next.filter((m) => !m.local).map(({ role, content }) => ({ role, content })),
        }),
      })
      const data = await r.json()
      setMessages([
        ...next,
        r.ok
          ? {
              role: 'assistant',
              content: data.reply,
              id: data.message_id,
              packages: data.packages,
              sources: data.sources,
              handover: leadDone ? null : data.handover,
              lead: data.handover && !leadDone ? 'open' : undefined,
            }
          : { role: 'assistant', content: `Sorry, something went wrong: ${data.detail ?? r.statusText}` },
      ])
    } catch (err) {
      setMessages([...next, { role: 'assistant', content: `Sorry, I couldn't reach the server (${String(err)}).` }])
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="chat">
      <div className="chat-bar">
        <button className="ghost" onClick={newChat} disabled={loading}>
          + New chat
        </button>
        {!leadDone && (
          <button className="consult" onClick={openConsultant}>
            📞 Talk to a consultant
          </button>
        )}
      </div>
      <div className="messages">
        {messages.length === 0 && (
          <div className="welcome">
            <h1>Hi, I'm Wanda 👋</h1>
            <p className="muted">Your holiday advisor. Ask me about packages, prices, visas, itineraries or policies.</p>
            <div className="chips">
              {STARTERS.map((s) => (
                <button key={s} className="chip" onClick={() => send(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`turn ${m.role}`}>
            <div className={`msg ${m.role}`}>
              {m.role === 'assistant' ? (
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
              ) : (
                m.content
              )}
            </div>
            {m.packages && m.packages.length > 0 && (
              <div className="pkg-row">
                {m.packages.map((p) => (
                  <PackageCard key={p.id} p={p} />
                ))}
              </div>
            )}
            {m.handover && m.lead === 'open' && (
              <LeadForm
                conversationId={conversationId}
                reason={m.handover.reason}
                message={m.handover.message}
                prefill={m.handover.prefill}
                onDone={(name) => {
                  update(i, { lead: 'done' })
                  setMessages((ms) => [
                    ...ms,
                    {
                      role: 'assistant',
                      local: true,
                      content: `Thanks ${name}! 🎉 A travel consultant will call you back shortly. Meanwhile, feel free to keep asking me anything.`,
                    },
                  ])
                }}
                onCancel={() => update(i, { lead: 'dismissed' })}
              />
            )}
            {m.handover && m.lead === 'dismissed' && !leadDone && (
              <button className="chip small" onClick={() => update(i, { lead: 'open' })}>
                Talk to a consultant
              </button>
            )}
            {m.role === 'assistant' && m.id && (
              <div className="feedback">
                <button className={m.feedback === 1 ? 'on' : ''} onClick={() => sendFeedback(i, m, 1)} aria-label="Helpful">
                  👍
                </button>
                <button className={m.feedback === -1 ? 'on' : ''} onClick={() => sendFeedback(i, m, -1)} aria-label="Not helpful">
                  👎
                </button>
              </div>
            )}
            {m.sources && m.sources.length > 0 && (
              <div className="sources">
                Sources:{' '}
                {m.sources.map((s) => (
                  <span key={s.source} className="source" title={s.source}>
                    {s.title}
                  </span>
                ))}
              </div>
            )}
          </div>
        ))}
        {loading && <div className="msg assistant muted typing">Wanda is typing…</div>}
        <div ref={endRef} />
      </div>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault()
          send(input)
        }}
      >
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Plan a honeymoon in Bali…" />
        <button disabled={loading || !input.trim()}>Send</button>
      </form>
    </section>
  )
}
