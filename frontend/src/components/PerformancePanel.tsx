import { useEffect, useState } from 'react'

type Row = {
  path: string; label: string; requests: number; first_token_p50: number | null; first_token_p90: number | null
  total_p50: number | null; total_p90: number | null; first_token_ok: number | null; total_ok: number | null
  prompt_tokens_avg: number | null; output_tokens_avg: number | null; prompt_eval_share: number | null
}
type Perf = { days: number; requests: number; targets: { first_token_ms: number; total_ms: number }; paths: Row[] }

const sec = (ms: number | null) => (ms == null ? '–' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)

/** Response times and token use per answer path (logged per request). */
export default function PerformancePanel() {
  const [p, setP] = useState<Perf | null>(null)
  useEffect(() => {
    const load = () => fetch('/api/admin/performance?days=7').then((r) => (r.ok ? r.json() : null)).then(setP).catch(() => {})
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])
  if (!p) return null
  return (
    <section className="panel wide">
      <header>
        <h2>Response times</h2>
        <p className="muted">
          Last {p.days} days, {p.requests} real requests (sample chats have no timings). Targets: first words within{' '}
          {p.targets.first_token_ms / 1000} s, full answer within {p.targets.total_ms / 1000} s.
        </p>
      </header>
      {p.paths.length === 0 ? (
        <p className="muted">No requests logged yet.</p>
      ) : (
        <div className="tbl-wrap">
          <table className="tbl perf">
            <thead>
              <tr>
                <th>Answer path</th><th>Requests</th><th>First words (median / p90)</th><th>Within {p.targets.first_token_ms / 1000} s</th>
                <th>Full answer (median / p90)</th><th>Within {p.targets.total_ms / 1000} s</th><th>Prompt / output tokens</th>
              </tr>
            </thead>
            <tbody>
              {p.paths.map((r) => (
                <tr key={r.path}>
                  <td>{r.label}</td>
                  <td>{r.requests}</td>
                  <td className="nowrap">{sec(r.first_token_p50)} / {sec(r.first_token_p90)}</td>
                  <td><span className={`score ${(r.first_token_ok ?? 0) >= 90 ? 'hi' : (r.first_token_ok ?? 0) >= 50 ? 'mid' : 'lo'}`}>{r.first_token_ok ?? '–'}%</span></td>
                  <td className="nowrap">{sec(r.total_p50)} / {sec(r.total_p90)}</td>
                  <td><span className={`score ${(r.total_ok ?? 0) >= 90 ? 'hi' : (r.total_ok ?? 0) >= 50 ? 'mid' : 'lo'}`}>{r.total_ok ?? '–'}%</span></td>
                  <td className="nowrap">
                    {r.prompt_tokens_avg ? `${r.prompt_tokens_avg.toLocaleString('en-IN')} / ${r.output_tokens_avg}` : '–'}
                    {r.prompt_eval_share != null && <div className="muted small-plain">{r.prompt_eval_share}% of time reading the prompt</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
