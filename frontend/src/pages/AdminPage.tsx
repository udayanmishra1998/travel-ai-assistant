import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

// Validated reference palette (dataviz skill): categorical slots 1 & 2, recessive ink and grid.
const C = { s1: '#257de0', s2: '#f47230', ink2: '#666666', grid: '#ececec' }

type Kpi = { value: number | null; delta: number | null; delta_unit: '%' | 'pp' | null }
type Dest = { destination: string; conversations: number; previous: number; growth: number | null; packages: number; offered: boolean; leads: number }
type Lead = {
  id: number; name: string; phone: string; email: string | null; destination: string; travel_month: string
  travellers: number | null; budget: number | null; reason_label: string; intent_score: number; status: string; created_at: string
}
type Dashboard = {
  days: number
  cost_per_contact_inr: number
  kpis: Record<string, Kpi>
  daily: { date: string; conversations: number; leads: number }[]
  intents: { intent: string; label: string; count: number }[]
  destinations: Dest[]
  trending: Dest[]
  opportunities: (Dest & { type: string; note: string })[]
  gaps: { question: string; count: number; kind: string }[]
  funnel: { stage: string; count: number }[]
  channels: { channel: string; count: number }[]
  lead_reasons: { reason: string; count: number }[]
  leads: Lead[]
  insights: string[]
}

const inr = (n: number | null | undefined) => (n == null ? '–' : '₹' + n.toLocaleString('en-IN'))
const shortDate = (d: string) => new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })

const KPI_DEFS: { key: string; label: string; fmt: (v: number) => string; hint?: string }[] = [
  { key: 'conversations', label: 'Conversations', fmt: (v) => v.toLocaleString('en-IN') },
  { key: 'leads', label: 'Leads captured', fmt: (v) => v.toLocaleString('en-IN') },
  { key: 'lead_rate', label: 'Chat → lead rate', fmt: (v) => `${v}%` },
  { key: 'deflection_rate', label: 'Resolved by assistant', fmt: (v) => `${v}%`, hint: 'Chats that needed no consultant' },
  { key: 'savings_inr', label: 'Est. contact-centre savings', fmt: (v) => inr(v) },
  { key: 'answer_rate', label: 'Questions answered', fmt: (v) => `${v}%` },
  { key: 'satisfaction', label: 'Positive feedback', fmt: (v) => `${v}%`, hint: '👍 share of rated answers' },
  { key: 'after_hours_share', label: 'Chats after hours', fmt: (v) => `${v}%`, hint: 'Before 9am or after 7pm IST' },
]

function Delta({ k }: { k: Kpi }) {
  if (k.delta == null) return null
  const up = k.delta >= 0
  return (
    <span className={`delta ${up ? 'up' : 'down'}`}>
      {up ? '▲' : '▼'} {Math.abs(k.delta)}
      {k.delta_unit === 'pp' ? ' pts' : '%'}
    </span>
  )
}

function Panel({ title, sub, children, wide }: { title: string; sub?: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <section className={`panel ${wide ? 'wide' : ''}`}>
      <header>
        <h2>{title}</h2>
        {sub && <p className="muted">{sub}</p>}
      </header>
      {children}
    </section>
  )
}

const tooltipStyle = { fontSize: 12, borderRadius: 8, border: '1px solid #e5e7eb' }

export default function AdminPage() {
  const [days, setDays] = useState(30)
  const [data, setData] = useState<Dashboard | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setError(null)
    fetch(`/api/admin/dashboard?days=${days}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.statusText)))
      .then(setData)
      .catch((e) => setError(String(e)))
  }, [days])

  async function setStatus(id: number, status: string) {
    setData((d) => d && { ...d, leads: d.leads.map((l) => (l.id === id ? { ...l, status } : l)) })
    await fetch(`/api/admin/leads/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }) })
  }

  if (error) return <section className="admin"><p className="lead-error">Couldn't load the dashboard: {error}</p></section>
  if (!data) return <section className="admin"><p className="muted">Loading insights…</p></section>

  const destData = data.destinations.slice(0, 10)
  const funnelMax = data.funnel[0]?.count || 1

  return (
    <section className="admin">
      <div className="admin-head">
        <div>
          <h1>Customer insights</h1>
          <p className="muted">
            What customers ask the travel assistant. <span className="badge">Includes sample data</span>
          </p>
        </div>
        <div className="range" role="group" aria-label="Date range">
          {[7, 30, 60, 90].map((d) => (
            <button key={d} className={d === days ? 'on' : ''} onClick={() => setDays(d)}>
              {d} days
            </button>
          ))}
        </div>
      </div>

      {data.insights.length > 0 && (
        <div className="insights">
          <h2>Key insights</h2>
          <ul>
            {data.insights.map((s) => (
              <li key={s}><ReactMarkdown>{s}</ReactMarkdown></li>
            ))}
          </ul>
        </div>
      )}

      <div className="kpis">
        {KPI_DEFS.map(({ key, label, fmt, hint }) => {
          const k = data.kpis[key]
          return (
            <div className="kpi" key={key} title={hint}>
              <div className="kpi-label">{label}</div>
              <div className="kpi-value">{k?.value == null ? '–' : fmt(k.value)}</div>
              <div className="kpi-foot">{k && <Delta k={k} />} <span className="muted">vs previous {data.days}d</span></div>
            </div>
          )
        })}
      </div>
      <p className="muted small">Savings assume ₹{data.cost_per_contact_inr} per call/email handled by an agent.</p>

      <div className="grid">
        <Panel title="Conversations and leads per day" wide>
          <div className="legend">
            <span><i style={{ background: C.s1 }} /> Conversations</span>
            <span><i style={{ background: C.s2 }} /> Leads</span>
          </div>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={data.daily} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
              <CartesianGrid stroke={C.grid} vertical={false} />
              <XAxis dataKey="date" tickFormatter={shortDate} tick={{ fontSize: 11, fill: C.ink2 }} minTickGap={24} axisLine={false} tickLine={false} />
              <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: C.ink2 }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} labelFormatter={shortDate} />
              <Line type="monotone" dataKey="conversations" name="Conversations" stroke={C.s1} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
              <Line type="monotone" dataKey="leads" name="Leads" stroke={C.s2} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
            </LineChart>
          </ResponsiveContainer>
        </Panel>

        <Panel title="Most asked-about destinations" sub="Chats mentioning each destination">
          <div className="legend">
            <span><i style={{ background: C.s1 }} /> We have packages</span>
            <span><i style={{ background: C.s2 }} /> No package yet</span>
          </div>
          <ResponsiveContainer width="100%" height={Math.max(200, destData.length * 28)}>
            <BarChart data={destData} layout="vertical" margin={{ top: 0, right: 24, left: 8, bottom: 0 }} barCategoryGap={4}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="destination" width={88} tick={{ fontSize: 12, fill: '#374151' }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: '#f3f4f6' }}
                formatter={(v: number, _n, p) => [`${v} chats · ${p.payload.packages} packages · ${p.payload.leads} leads`, '']} />
              <Bar dataKey="conversations" radius={[0, 4, 4, 0]} label={{ position: 'right', fontSize: 11, fill: C.ink2 }}>
                {destData.map((d) => <Cell key={d.destination} fill={d.offered ? C.s1 : C.s2} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Panel>

        <Panel title="What customers want" sub="Intent of each customer message">
          <ResponsiveContainer width="100%" height={Math.max(200, data.intents.length * 26)}>
            <BarChart data={data.intents} layout="vertical" margin={{ top: 0, right: 28, left: 8, bottom: 0 }} barCategoryGap={4}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="label" width={150} tick={{ fontSize: 12, fill: '#374151' }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: '#f3f4f6' }} formatter={(v: number) => [`${v} messages`, '']} />
              <Bar dataKey="count" fill={C.s1} radius={[0, 4, 4, 0]} label={{ position: 'right', fontSize: 11, fill: C.ink2 }} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>

        <Panel title="Demand vs supply: product opportunities" sub="High demand where we have no or few packages">
          <table className="tbl">
            <thead><tr><th>Destination</th><th>Chats</th><th>Packages</th><th>Leads</th><th>Action</th></tr></thead>
            <tbody>
              {data.opportunities.map((o) => (
                <tr key={o.destination}>
                  <td><strong>{o.destination}</strong></td>
                  <td>{o.conversations}{o.growth != null && <span className={`growth ${o.growth >= 0 ? 'up' : 'down'}`}> {o.growth >= 0 ? '+' : ''}{o.growth}%</span>}</td>
                  <td>{o.packages}</td>
                  <td>{o.leads}</td>
                  <td><span className={`tag ${o.type === 'New package' ? 'new' : 'expand'}`}>{o.type}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel title="Trending destinations" sub={`Change vs previous ${data.days} days`}>
          <table className="tbl">
            <thead><tr><th>Destination</th><th>Chats</th><th>Before</th><th>Change</th></tr></thead>
            <tbody>
              {data.trending.map((t) => (
                <tr key={t.destination}>
                  <td><strong>{t.destination}</strong>{!t.offered && <span className="tag new small">No package</span>}</td>
                  <td>{t.conversations}</td>
                  <td>{t.previous}</td>
                  <td className={`growth ${t.growth! >= 0 ? 'up' : 'down'}`}>{t.growth! >= 0 ? '▲' : '▼'} {Math.abs(t.growth!)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel title="Information gaps" sub="Questions the assistant couldn't answer or got 👎. Add these to the knowledge base">
          <table className="tbl">
            <thead><tr><th>Question</th><th>Times</th><th>Type</th></tr></thead>
            <tbody>
              {data.gaps.map((g) => (
                <tr key={g.question}>
                  <td>{g.question}</td>
                  <td>{g.count}</td>
                  <td><span className={`tag ${g.kind === 'Unanswered' ? 'new' : 'expand'}`}>{g.kind}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel title="Enquiry funnel" sub="From chat to booking">
          <div className="funnel">
            {data.funnel.map((f, i) => (
              <div className="funnel-row" key={f.stage}>
                <div className="funnel-label">{f.stage}</div>
                <div className="funnel-track">
                  <div className="funnel-bar" style={{ width: `${Math.max(2, (100 * f.count) / funnelMax)}%` }} />
                </div>
                <div className="funnel-num">
                  {f.count}
                  {i > 0 && <span className="muted"> · {Math.round((100 * f.count) / funnelMax)}%</span>}
                </div>
              </div>
            ))}
          </div>
          <div className="mini-split">
            <div>
              <h3>Channels</h3>
              {data.channels.map((c) => <div key={c.channel} className="kv"><span className="cap">{c.channel}</span><span>{c.count}</span></div>)}
            </div>
            <div>
              <h3>Why leads came in</h3>
              {data.lead_reasons.map((r) => <div key={r.reason} className="kv"><span>{r.reason}</span><span>{r.count}</span></div>)}
            </div>
          </div>
        </Panel>

        <Panel title="Leads for consultants" sub="Newest first. Update the status as you follow up" wide>
          <div className="tbl-wrap">
            <table className="tbl leads">
              <thead>
                <tr><th>Date</th><th>Name</th><th>Phone</th><th>Destination</th><th>Month</th><th>Pax</th><th>Budget</th><th>Reason</th><th>Intent</th><th>Status</th></tr>
              </thead>
              <tbody>
                {data.leads.map((l) => (
                  <tr key={l.id}>
                    <td>{shortDate(l.created_at)}</td>
                    <td>{l.name}</td>
                    <td className="nowrap">{l.phone}</td>
                    <td>{l.destination || '–'}</td>
                    <td>{l.travel_month || '–'}</td>
                    <td>{l.travellers ?? '–'}</td>
                    <td className="nowrap">{inr(l.budget)}</td>
                    <td>{l.reason_label}</td>
                    <td><span className={`score ${l.intent_score >= 70 ? 'hi' : l.intent_score >= 50 ? 'mid' : 'lo'}`}>{l.intent_score}</span></td>
                    <td>
                      <select value={l.status} onChange={(e) => setStatus(l.id, e.target.value)} aria-label={`Status for ${l.name}`}>
                        {['new', 'contacted', 'converted', 'lost'].map((s) => <option key={s} value={s}>{s}</option>)}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </section>
  )
}
