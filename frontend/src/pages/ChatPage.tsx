import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import ResultCards, { PhotoCredit, type BookingRequest, type Photo, type Result } from '../components/ResultCards'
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
  photo?: Photo | null
  held_until?: string | null // price is held for this chat until then
}
type Source = { source: string; title: string; category: string; url?: string }
type Handover = { reason: string; message: string; prefill?: Prefill }
type Msg = {
  role: 'user' | 'assistant'
  content: string
  id?: number
  packages?: Package[]
  results?: Result[]
  sources?: Source[]
  handover?: Handover | null
  lead?: 'open' | 'done' | 'dismissed'
  feedback?: number
  local?: boolean // UI-only message, not sent to the model
  streaming?: boolean
  status?: string
}

const STARTERS = [
  'Honeymoon under ₹1 lakh in May',
  'Family trip to Dubai, budget ₹80k',
  'Compare Bali and Thailand',
  'What documents do I need for a Schengen visa?',
  'Flights from Delhi to Bali',
  'Train from Jaipur to Udaipur',
  'Best time to visit Japan?',
]

// The conversation id is kept in this browser so a reload continues the same chat.
const CONV_KEY = 'travel-assistant-conversation'
function newConversationId() {
  const id = crypto.randomUUID()
  try {
    localStorage.setItem(CONV_KEY, id)
  } catch {
    /* storage unavailable: chat still works, just not restored */
  }
  return id
}
function loadConversationId() {
  try {
    const id = localStorage.getItem(CONV_KEY)
    if (id) return id
  } catch {
    /* ignore */
  }
  return newConversationId()
}

const inr = (n: number) => '₹' + n.toLocaleString('en-IN')

function PackageCard({ p }: { p: Package }) {
  return (
    <article className="pkg">
      <div className="pkg-img">
        <img src={p.photo?.url ?? p.image} alt={p.destination} loading="lazy" />
        {p.photo && <PhotoCredit p={p.photo} />}
      </div>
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
        {p.held_until && (
          <div className="pkg-hold" title="Asking again won't raise this price">
            🔒 Price held for you until{' '}
            {new Date(p.held_until).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}
          </div>
        )}
      </div>
    </article>
  )
}

export default function ChatPage() {
  const [conversationId, setConversationId] = useState(loadConversationId)
  const [messages, setMessages] = useState<Msg[]>([])
  const [restoring, setRestoring] = useState(true)

  // Restore the stored conversation (last 20 messages) after a reload.
  useEffect(() => {
    let cancelled = false
    fetch(`/api/conversations/${conversationId}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (cancelled || !d) return
        const restored: Msg[] = d.messages.map((m: Msg) => ({ ...m, lead: undefined, handover: null }))
        if (d.lead_captured) restored.push({ role: 'assistant', local: true, content: 'A travel consultant has your details and will call you back.', lead: 'done' })
        setMessages(restored)
      })
      .catch(() => {})
      .finally(() => !cancelled && setRestoring(false))
    return () => {
      cancelled = true
    }
  }, [conversationId])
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

  // "Request booking" on a flight, train, bus, stay or package card opens the consultant form pre-filled.
  function requestBooking(b: BookingRequest) {
    setMessages((ms) => [
      ...ms,
      {
        role: 'assistant',
        local: true,
        content: `Great choice! Share your details and a travel consultant will confirm availability and book it for you:\n\n**${b.summary}**`,
        handover: { reason: 'booking_intent', message: 'Usually within 2 working hours.', prefill: { destination: b.destination, notes: b.summary } },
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
    setConversationId(newConversationId())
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
    // Placeholder assistant message that fills in as tokens stream.
    const idx = next.length
    setMessages([...next, { role: 'assistant', content: '', streaming: true }])
    const fail = (msg: string) => update(idx, { content: `Sorry, ${msg}`, streaming: false })

    try {
      const r = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_id: conversationId, message: text }),
      })
      if (!r.ok || !r.body) {
        const d = await r.json().catch(() => ({}))
        return fail(`something went wrong: ${d.detail ?? r.statusText}`)
      }

      const reader = r.body.getReader()
      const decoder = new TextDecoder()
      let buf = ''
      let draft = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        let sep
        while ((sep = buf.indexOf('\n\n')) !== -1) {
          const line = buf.slice(0, sep).trim()
          buf = buf.slice(sep + 2)
          if (!line.startsWith('data:')) continue
          const ev = JSON.parse(line.slice(5))
          if (ev.type === 'status') {
            update(idx, { status: ev.text })
          } else if (ev.type === 'token') {
            draft += ev.text
            update(idx, { content: draft })
          } else if (ev.type === 'done') {
            update(idx, {
              content: ev.reply, // final cleaned text replaces the streamed draft
              streaming: false,
              id: ev.message_id,
              packages: ev.packages,
              results: ev.results,
              sources: ev.sources,
              handover: leadDone ? null : ev.handover,
              lead: ev.handover && !leadDone ? 'open' : undefined,
            })
          } else if (ev.type === 'error') {
            fail(`something went wrong: ${ev.detail}`)
          }
        }
      }
    } catch (err) {
      fail(`I couldn't reach the server (${String(err)}).`)
    } finally {
      setLoading(false)
      update(idx, { streaming: false })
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
        {!restoring && messages.length === 0 && (
          <div className="welcome">
            <h1>Hi, I'm Wanda 👋</h1>
            <p className="muted">
              Your holiday advisor at Wanderly Holidays. I can find a package for your budget and dates, compare trips, explain
              visas, look up flights, trains and hotels, and connect you with a consultant.
            </p>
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
              {m.role === 'assistant' && m.streaming && !m.content ? (
                <span className="muted typing-dots">
                  {m.status ? m.status.replace(/…$/, '') : 'Wanda is checking our packages'}
                  <span>.</span><span>.</span><span>.</span>
                </span>
              ) : m.role === 'assistant' ? (
                <div className={m.streaming ? 'md streaming' : 'md'}>
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                </div>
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
            {m.results && m.results.length > 0 && <ResultCards results={m.results} onBook={requestBooking} />}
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
                {m.sources.filter((s) => !(s.url && m.results?.some((r) => r.kind === 'web'))).map((s) => (
                  s.url ? (
                    <a key={s.source} className="source web" href={s.url} target="_blank" rel="noopener noreferrer" title={s.url}>
                      🌐 {s.title.length > 48 ? s.title.slice(0, 46) + '…' : s.title}
                    </a>
                  ) : (
                    <span key={s.source} className="source" title={s.source}>
                      {s.title}
                    </span>
                  )
                ))}
              </div>
            )}
          </div>
        ))}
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
