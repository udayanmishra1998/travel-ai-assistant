import { Fragment, useCallback, useEffect, useState } from 'react'
import ContentPanel from '../components/ContentPanel'
import PerformancePanel from '../components/PerformancePanel'
import { AudiencesPanel, InterestsPanel, SegmentsPanel, type Audience, type Interest, type Segment } from '../components/AudiencePanels'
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
const C = { s1: '#257de0', s2: '#f47230', s3: '#00b894', ink2: '#666666', grid: '#ececec' }

type Kpi = { value: number | null; delta: number | null; delta_unit: '%' | 'pp' | null }
type Dest = { destination: string; conversations: number; previous: number; growth: number | null; packages: number; offered: boolean; leads: number }
type Lead = {
  id: number; name: string; phone: string; email: string | null; destination: string; travel_month: string
  travellers: number | null; budget: number | null; reason_label: string; intent_score: number; status: string; created_at: string
  conversation_id?: string | null
  summary?: string | null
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
  funnel: { stage: string; count: number; pct: number | null }[]
  data: DataScope
  data_mix: { sample: number; real: number }
  segments: Segment[]
  interests: Interest[]
  audiences: Audience[]
  channels: { channel: string; count: number }[]
  lead_reasons: { reason: string; count: number }[]
  leads: Lead[]
  insights: string[]
  generated_at: string
  travel: Travel
}
type DataScope = 'all' | 'real' | 'sample'
const isSample = (id?: string | null) => !!id && id.startsWith('seed-')

type Route = { type: string; origin: string; destination: string; searches: number; previous: number; growth: number | null; found_rate: number | null }
type Travel = {
  mix: { type: string; searches: number; previous: number; growth: number | null }[]
  routes: Route[]
  trending_routes: Route[]
  hotels: { city: string; searches: number; previous: number; growth: number | null; found_rate: number | null; stars: Record<string, number> }[]
  departure_cities: { city: string; flight: number; train: number; bus: number; total: number }[]
  unmet: { type: string; origin: string; destination: string; searches: number; label: string }[]
  unmet_destinations: { destination: string; searches: number; by_type: Record<string, number> }[]
  web_searches: number
  web_share: number | null
}

type PriceRow = {
  id: string; name: string; destination: string; base_price: number; current_pct: number; current_price: number
  enquiries: number; previous: number; growth: number | null; leads: number; booking_intent: number
  suggestion: { pct: number; price: number; reason: string } | null
}
type Pricing = {
  rules: { window_days: number; max_up_pct: number; step_pct: number; min_enquiries: number; hold_hours: number }
  packages: PriceRow[]
  pending: number
  active_holds: number
  history: { id: number; name: string; action: string; old_pct: number; new_pct: number; new_price: number; reason: string | null; created_at: string }[]
}

const REFRESH_MS = 30_000
const TYPE_ICON: Record<string, string> = { Flight: '✈️', Train: '🚆', Bus: '🚌', Hotel: '🏨' }

function Growth({ g }: { g: number | null }) {
  if (g == null) return <span className="muted small-inline">new</span>
  return <span className={`growth ${g >= 0 ? 'up' : 'down'}`}>{g >= 0 ? '▲' : '▼'} {Math.abs(g)}%</span>
}

function Coverage({ rate }: { rate: number | null }) {
  if (rate == null) return null
  return rate >= 50 ? <span className="tag ok">In our data</span> : <span className="tag new">Not in our data</span>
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
  const [scope, setScope] = useState<DataScope>('all')
  const [costDraft, setCostDraft] = useState<string | null>(null)
  const [data, setData] = useState<Dashboard | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [pricing, setPricing] = useState<Pricing | null>(null)
  const [deciding, setDeciding] = useState<string | null>(null)

  const load = useCallback(
    async (silent = false) => {
      if (!silent) setError(null)
      setRefreshing(true)
      try {
        const r = await fetch(`/api/admin/dashboard?days=${days}&data=${scope}`)
        if (!r.ok) throw new Error(r.statusText)
        setData(await r.json())
        const pr = await fetch('/api/admin/pricing')
        if (pr.ok) setPricing(await pr.json())
        setUpdatedAt(new Date())
        setError(null)
      } catch (e) {
        if (!silent) setError(String(e))
      } finally {
        setRefreshing(false)
      }
    },
    [days, scope],
  )

  async function saveCost() {
    const v = Number(costDraft)
    if (!Number.isFinite(v) || v < 0) return
    await fetch('/api/admin/settings/cost-per-contact', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cost_per_contact_inr: Math.round(v) }),
    })
    setCostDraft(null)
    load(true)
  }

  // Load now, then refresh every 30s while the tab is visible, so new chats show up live.
  useEffect(() => {
    load()
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') load(true)
    }, REFRESH_MS)
    const onVisible = () => document.visibilityState === 'visible' && load(true)
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [load])

  async function decidePrice(id: string, action: 'approved' | 'dismissed', pct: number, reason?: string) {
    setDeciding(id)
    try {
      const r = await fetch(`/api/admin/pricing/${id}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, adjustment_pct: pct, reason }),
      })
      if (!r.ok) throw new Error(r.statusText)
      const pr = await fetch('/api/admin/pricing')
      if (pr.ok) setPricing(await pr.json())
    } finally {
      setDeciding(null)
    }
  }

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
            What customers ask the travel assistant.{' '}
            {data.data_mix.sample > 0 && scope !== 'real' && (
              <span className="badge" title="Seeded conversations generated for the demo, not real customers">
                {scope === 'sample' ? 'Sample data only' : `Includes ${data.data_mix.sample} sample chats`}
              </span>
            )}
          </p>
          <p className="muted live">
            <span className={`dot ${refreshing ? 'busy' : ''}`} aria-hidden /> Live · updated{' '}
            {updatedAt?.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })} · refreshes every 30s{' '}
            <button className="link" onClick={() => load()} disabled={refreshing}>Refresh now</button>
          </p>
        </div>
        <div className="head-controls">
        <div className="range" role="group" aria-label="Which chats to include">
          {([['all', 'All chats'], ['real', `Real (${data.data_mix.real})`], ['sample', `Sample (${data.data_mix.sample})`]] as const).map(([k, label]) => (
            <button key={k} className={k === scope ? 'on' : ''} onClick={() => setScope(k)}>{label}</button>
          ))}
        </div>
        <div className="range" role="group" aria-label="Date range">
          {[7, 30, 60, 90].map((d) => (
            <button key={d} className={d === days ? 'on' : ''} onClick={() => setDays(d)}>
              {d} days
            </button>
          ))}
        </div>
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
      <p className="muted small cost-line">
        Savings assume{' '}
        {costDraft == null ? (
          <>
            <strong>₹{data.cost_per_contact_inr}</strong> per call/email handled by an agent.{' '}
            <button type="button" className="link" onClick={() => setCostDraft(String(data.cost_per_contact_inr))}>Edit</button>
          </>
        ) : (
          <span className="cost-edit">
            ₹<input type="number" min={0} step={10} value={costDraft} aria-label="Cost per contact in rupees"
              onChange={(e) => setCostDraft(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && saveCost()} autoFocus />
            per call/email handled by an agent.{' '}
            <button type="button" className="link" onClick={saveCost}>Save</button>{' '}
            <button type="button" className="link" onClick={() => setCostDraft(null)}>Cancel</button>
          </span>
        )}
      </p>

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

        <div className="section-head wide">
          <h2>Who's asking and what they want</h2>
          <p className="muted">Segments, interests and the audiences worth a campaign.</p>
        </div>
        <SegmentsPanel rows={data.segments} />
        <InterestsPanel rows={data.interests} days={data.days} />
        <AudiencesPanel rows={data.audiences} />

        <div className="section-head wide">
          <h2>Flights, trains &amp; hotels demand</h2>
          <p className="muted">What customers search for beyond packages: routes, departure cities and stays.</p>
        </div>

        <div className="travel-mix wide">
          {data.travel.mix.map((m) => (
            <div className="kpi" key={m.type}>
              <div className="kpi-label">{TYPE_ICON[m.type]} {m.type} searches</div>
              <div className="kpi-value">{m.searches}</div>
              <div className="kpi-foot"><Growth g={m.growth} /> <span className="muted">vs previous {data.days}d</span></div>
            </div>
          ))}
          <div className="kpi" title="Answers that used the web search fallback">
            <div className="kpi-label">🌐 Answered via web search</div>
            <div className="kpi-value">{data.travel.web_searches}</div>
            <div className="kpi-foot"><span className="muted">{data.travel.web_share ?? 0}% of answers</span></div>
          </div>
        </div>

        <Panel title="Top searched routes" sub="Flight, train and bus searches by route">
          <div className="tbl-wrap short">
            <table className="tbl">
              <thead><tr><th>Route</th><th>Searches</th><th>Change</th><th>Data</th></tr></thead>
              <tbody>
                {data.travel.routes.map((r) => (
                  <tr key={`${r.type}-${r.origin}-${r.destination}`}>
                    <td><span aria-label={r.type} title={r.type}>{TYPE_ICON[r.type]}</span> <strong>{r.origin} → {r.destination}</strong></td>
                    <td>{r.searches}</td>
                    <td><Growth g={r.growth} /></td>
                    <td><Coverage rate={r.found_rate} /></td>
                  </tr>
                ))}
                {data.travel.routes.length === 0 && <tr><td colSpan={4} className="muted">No route searches in this period yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel title="Unmet travel demand" sub="Flight, train and hotel searches we had no data for. Candidates for new supply or partners">
          <ResponsiveContainer width="100%" height={Math.max(160, data.travel.unmet_destinations.length * 28)}>
            <BarChart data={data.travel.unmet_destinations} layout="vertical" margin={{ top: 0, right: 28, left: 8, bottom: 0 }} barCategoryGap={4}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="destination" width={88} tick={{ fontSize: 12, fill: '#374151' }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: '#f3f4f6' }}
                formatter={(v: number, _n, p) => [`${v} searches (${Object.entries(p.payload.by_type).map(([k, n]) => `${n} ${k.toLowerCase()}`).join(', ')})`, '']} />
              <Bar dataKey="searches" fill={C.s2} radius={[0, 4, 4, 0]} label={{ position: 'right', fontSize: 11, fill: C.ink2 }} />
            </BarChart>
          </ResponsiveContainer>
          {data.travel.unmet.length > 0 && (
            <div className="kv-list">
              <h3>Top unmet searches</h3>
              {data.travel.unmet.slice(0, 5).map((u) => (
                <div className="kv" key={u.label + u.type}><span>{TYPE_ICON[u.type]} {u.label}</span><span>{u.searches}</span></div>
              ))}
            </div>
          )}
        </Panel>

        <Panel title="Departure cities" sub="Where customers want to travel from">
          <div className="legend">
            <span><i style={{ background: C.s1 }} /> Flights</span>
            <span><i style={{ background: C.s2 }} /> Trains</span>
            <span><i style={{ background: C.s3 }} /> Buses</span>
          </div>
          <ResponsiveContainer width="100%" height={Math.max(160, data.travel.departure_cities.length * 28)}>
            <BarChart data={data.travel.departure_cities} layout="vertical" margin={{ top: 0, right: 28, left: 8, bottom: 0 }} barCategoryGap={4}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="city" width={88} tick={{ fontSize: 12, fill: '#374151' }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: '#f3f4f6' }} />
              <Bar dataKey="flight" name="Flights" stackId="a" fill={C.s1} stroke="#fff" strokeWidth={1} />
              <Bar dataKey="train" name="Trains" stackId="a" fill={C.s2} stroke="#fff" strokeWidth={1} />
              <Bar dataKey="bus" name="Buses" stackId="a" fill={C.s3} stroke="#fff" strokeWidth={1} radius={[0, 4, 4, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>

        <Panel title="Stay demand by city" sub="Hotel and other stay searches, star level asked for, and whether we have stays there">
          <div className="tbl-wrap short">
            <table className="tbl">
              <thead><tr><th>City</th><th>Searches</th><th>Change</th><th>Stars asked</th><th>Data</th></tr></thead>
              <tbody>
                {data.travel.hotels.map((h) => (
                  <tr key={h.city}>
                    <td><strong>{h.city}</strong></td>
                    <td>{h.searches}</td>
                    <td><Growth g={h.growth} /></td>
                    <td className="nowrap">{Object.keys(h.stars).length ? Object.entries(h.stars).map(([s, n]) => `${s}★×${n}`).join(' ') : <span className="muted">any</span>}</td>
                    <td><Coverage rate={h.found_rate} /></td>
                  </tr>
                ))}
                {data.travel.hotels.length === 0 && <tr><td colSpan={5} className="muted">No hotel searches in this period yet.</td></tr>}
              </tbody>
            </table>
          </div>
          {data.travel.trending_routes.length > 0 && (
            <div className="kv-list">
              <h3>Fastest-rising routes</h3>
              {data.travel.trending_routes.map((r) => (
                <div className="kv" key={`t-${r.type}-${r.origin}-${r.destination}`}>
                  <span>{TYPE_ICON[r.type]} {r.origin} → {r.destination}</span><Growth g={r.growth} />
                </div>
              ))}
            </div>
          )}
        </Panel>

        {pricing && (
          <section className="panel wide">
            <header>
              <h2>
                Demand-based pricing
                {pricing.pending > 0 && <span className="pending-badge">{pricing.pending} to review</span>}
              </h2>
              <p className="muted">
                Suggested from total demand across all customers. Nothing changes for customers until you approve it.
              </p>
            </header>
            <p className="muted pricing-rules">
              Rules: enquiries in the last {pricing.rules.window_days} days vs the {pricing.rules.window_days} before, at least{' '}
              {pricing.rules.min_enquiries} chats · never below base price, at most +{pricing.rules.max_up_pct}% · prices quoted in a
              chat are held for {pricing.rules.hold_hours}h, so asking again never raises them ({pricing.active_holds} active holds)
            </p>
            <div className="tbl-wrap short">
              <table className="tbl">
                <thead>
                  <tr><th>Package</th><th>Base</th><th>Live price</th><th>Chats ({pricing.rules.window_days}d)</th><th>Leads</th><th>Suggestion</th><th></th></tr>
                </thead>
                <tbody>
                  {pricing.packages.map((p) => (
                    <tr key={p.id}>
                      <td><strong>{p.name}</strong><div className="muted small-inline">{p.destination}</div></td>
                      <td className="nowrap">{inr(p.base_price)}</td>
                      <td className="nowrap">
                        {inr(p.current_price)}
                        {p.current_pct > 0 && <span className="price-up"> +{p.current_pct}%</span>}
                      </td>
                      <td className="nowrap">{p.previous} → {p.enquiries} <Growth g={p.growth} /></td>
                      <td>{p.leads}</td>
                      <td className="sugg">
                        {p.suggestion ? (
                          <>
                            {p.suggestion.pct > p.current_pct ? '▲' : '▼'} {inr(p.suggestion.price)}{' '}
                            ({p.suggestion.pct > 0 ? `+${p.suggestion.pct}%` : 'base price'})
                            <small>{p.suggestion.reason}</small>
                          </>
                        ) : (
                          <span className="muted">No change</span>
                        )}
                      </td>
                      <td className="nowrap">
                        {p.suggestion && (
                          <>
                            <button className="btn-sm primary" disabled={deciding === p.id}
                              onClick={() => decidePrice(p.id, 'approved', p.suggestion!.pct, p.suggestion!.reason)}>Approve</button>
                            <button className="btn-sm" disabled={deciding === p.id}
                              onClick={() => decidePrice(p.id, 'dismissed', p.suggestion!.pct, p.suggestion!.reason)}>Dismiss</button>
                          </>
                        )}
                        {!p.suggestion && p.current_pct > 0 && (
                          <button className="btn-sm" disabled={deciding === p.id}
                            onClick={() => decidePrice(p.id, 'approved', 0, 'Reset to base price by admin')}>Reset to base</button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {pricing.history.length > 0 && (
              <div className="kv-list">
                <h3>Recent pricing decisions</h3>
                {pricing.history.slice(0, 5).map((h) => (
                  <div className="kv" key={h.id}>
                    <span>
                      {h.action === 'approved' ? '✅' : '✖️'} {h.name}: {h.action === 'approved' ? `${h.old_pct}% → ${h.new_pct}% (${inr(h.new_price)})` : `dismissed +${h.new_pct}%`}
                    </span>
                    <span className="muted">{new Date(h.created_at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}</span>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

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

        <Panel title="Enquiry funnel" sub="Conversations that reached each stage, as a share of all conversations">
          <div className="funnel">
            {data.funnel.map((f, i) => (
              <div className="funnel-row" key={f.stage}>
                <div className="funnel-label">{f.stage}</div>
                <div className="funnel-track">
                  <div className="funnel-bar" style={{ width: `${Math.max(2, (100 * f.count) / funnelMax)}%` }} />
                </div>
                <div className="funnel-num">
                  {f.count}
                  {i > 0 && <span className="muted"> · {f.pct ?? 0}%</span>}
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
                  <Fragment key={l.id}>
                  <tr className={l.summary ? 'has-summary' : undefined}>
                    <td>{shortDate(l.created_at)}</td>
                    <td>{l.name}{isSample(l.conversation_id) && <span className="tag-sample" title="Seeded demo data, not a real customer">sample</span>}</td>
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
                  {l.summary && (
                    <tr className="lead-summary">
                      <td />
                      <td colSpan={9}>
                        <details>
                          <summary>Conversation summary</summary>
                          <pre>{l.summary}</pre>
                        </details>
                      </td>
                    </tr>
                  )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
        <PerformancePanel />
        <ContentPanel />
      </div>
    </section>
  )
}
