// Segments (A4), interest trends (A2) and marketing audiences (A8) for the insights dashboard.
import { useState } from 'react'

export type Segment = {
  segment: string; label: string; conversations: number; share: number | null; growth: number | null
  top_destinations: string[]; top_interests: string[]; median_budget: number | null; lead_rate: number | null; price_rate: number | null
}
export type Interest = {
  theme: string; conversations: number; previous: number; growth: number | null; share: number | null; weekly: number[]; top_destination: string
}
export type Audience = {
  name: string; segment: string; theme: string; size: number; reachable: number; booked: number
  package: { id: string; name: string; price: number }
  offer: { title: string; benefit: string; status: string } | null
  message: string
}

const BAR = '#257de0'
const inr = (v: number | null) => (v == null ? '–' : `₹${v.toLocaleString('en-IN')}`)
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

function Change({ g }: { g: number | null }) {
  if (g == null) return <span className="muted">new</span>
  const up = g >= 0
  return <span className={up ? 'up' : 'down'}>{up ? '▲' : '▼'} {Math.abs(g)}%</span>
}

/** Weekly counts as small bars; hover a bar for its value. */
function WeekBars({ weekly }: { weekly: number[] }) {
  const max = Math.max(1, ...weekly)
  const w = 10, gap = 3, h = 26
  return (
    <svg width={weekly.length * (w + gap)} height={h} role="img" aria-label={`Weekly: ${weekly.join(', ')}`}>
      {weekly.map((n, i) => {
        const bh = Math.max(n ? 3 : 1, (n / max) * (h - 2))
        return (
          <rect key={i} x={i * (w + gap)} y={h - bh} width={w} height={bh} rx={2} fill={n ? BAR : '#d1d5db'}>
            <title>{`Week ${i + 1}${i === weekly.length - 1 ? ' (so far)' : ''}: ${n} chats`}</title>
          </rect>
        )
      })}
    </svg>
  )
}

export function SegmentsPanel({ rows }: { rows: Segment[] }) {
  const max = Math.max(1, ...rows.map((r) => r.share ?? 0))
  return (
    <section className="panel wide">
      <header>
        <h2>Customer segments</h2>
        <p className="muted">Who is asking, from what customers say in the chat (trip type, or "solo"). One segment per conversation.</p>
      </header>
      <div className="tbl-wrap">
        <table className="tbl seg">
          <thead>
            <tr><th>Segment</th><th>Chats</th><th>Share</th><th>Change</th><th>Most asked about</th><th>Interests</th>
              <th>Median budget</th><th>Asked price</th><th>Became leads</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.segment} className={r.segment === 'unknown' ? 'muted-row' : undefined}>
                <td><strong>{r.label}</strong></td>
                <td>{r.conversations}</td>
                <td className="nowrap">
                  <span className="share-bar" style={{ width: `${(60 * (r.share ?? 0)) / max}px` }} /> {r.share ?? 0}%
                </td>
                <td><Change g={r.growth} /></td>
                <td>{r.top_destinations.join(', ') || '–'}</td>
                <td>{r.top_interests.map(cap).join(', ') || '–'}</td>
                <td className="nowrap">{r.median_budget ? `${inr(r.median_budget)}` : '–'}</td>
                <td>{r.price_rate ?? 0}%</td>
                <td>{r.lead_rate ?? 0}%</td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={9} className="muted">No conversations in this period.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export function InterestsPanel({ rows, days }: { rows: Interest[]; days: number }) {
  return (
    <section className="panel wide">
      <header>
        <h2>Interest trends</h2>
        <p className="muted">What customers say they enjoy, in chats this period vs the previous {days} days. Bars: chats per week.</p>
      </header>
      <div className="tbl-wrap">
        <table className="tbl">
          <thead><tr><th>Interest</th><th>Chats</th><th>Change</th><th>By week</th><th>Top place</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.theme}>
                <td><strong>{cap(r.theme)}</strong></td>
                <td>{r.conversations}</td>
                <td><Change g={r.growth} /></td>
                <td><WeekBars weekly={r.weekly} /></td>
                <td>{r.top_destination || '–'}</td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={5} className="muted">No interests mentioned yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export function AudiencesPanel({ rows }: { rows: Audience[] }) {
  const [copied, setCopied] = useState<string | null>(null)
  async function copy(a: Audience) {
    try {
      await navigator.clipboard.writeText(a.message)
      setCopied(a.name)
      setTimeout(() => setCopied(null), 1500)
    } catch {
      /* clipboard blocked: the text is visible to select */
    }
  }
  return (
    <section className="panel wide">
      <header>
        <h2>Marketing audiences</h2>
        <p className="muted">
          Segment × interest groups worth a campaign, with the package they asked about that fits best and an offer that
          applies. <strong>Reachable</strong> = left contact details (only they can be messaged).
        </p>
      </header>
      <div className="tbl-wrap">
        <table className="tbl aud">
          <thead><tr><th>Audience</th><th>Chats</th><th>Reachable</th><th>Promote</th><th>Offer</th><th>Suggested message</th></tr></thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.name}>
                <td><strong>{a.name}</strong></td>
                <td>{a.size}</td>
                <td>{a.reachable}{a.booked > 0 && <div className="muted small-plain">{a.booked} booked</div>}</td>
                <td>{a.package.name}<div className="muted small-plain">{inr(a.package.price)} per person</div></td>
                <td>{a.offer ? <>{a.offer.title}{a.offer.status === 'upcoming' && <div className="muted small-plain">coming soon</div>}</> : <span className="muted">–</span>}</td>
                <td className="aud-msg">
                  <span>{a.message}</span>
                  <button type="button" className="link" onClick={() => copy(a)}>{copied === a.name ? 'Copied' : 'Copy'}</button>
                </td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={6} className="muted">Not enough chats in this period to form audiences (4+ chats each).</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  )
}
