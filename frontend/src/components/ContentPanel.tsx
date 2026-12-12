import { useCallback, useEffect, useState } from 'react'

type Doc = {
  source: string; title: string; category: string; status: 'draft' | 'approved' | 'retired'; version: number
  chunks: number; file_updated_at: string | null; status_changed_at: string | null; note: string | null
}
type Hist = { id: number; source: string; event: string; version: number | null; created_at: string }

const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '–'

/** Content governance: only approved documents are used in answers. */
export default function ContentPanel() {
  const [docs, setDocs] = useState<Doc[]>([])
  const [hist, setHist] = useState<Hist[]>([])
  const [filter, setFilter] = useState<'all' | Doc['status']>('all')
  const [busy, setBusy] = useState<string | null>(null)

  const load = useCallback(async () => {
    const r = await fetch('/api/admin/documents')
    if (r.ok) {
      const j = await r.json()
      setDocs(j.documents)
      setHist(j.history)
    }
  }, [])
  useEffect(() => {
    load()
    const t = setInterval(load, 15000) // picks up files the watcher adds or changes
    return () => clearInterval(t)
  }, [load])

  async function setStatus(source: string, status: Doc['status']) {
    setBusy(source)
    await fetch('/api/admin/documents/status', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source, status }),
    })
    await load()
    setBusy(null)
  }

  const counts = { draft: 0, approved: 0, retired: 0 }
  docs.forEach((d) => counts[d.status]++)
  const shown = filter === 'all' ? docs : docs.filter((d) => d.status === filter)

  return (
    <section className="panel wide">
      <header>
        <h2>Knowledge content</h2>
        <p className="muted">
          Only <strong>approved</strong> documents are used in answers. New files in <code>data/</code> arrive as drafts;
          edited files are re-indexed automatically and get a new version.
        </p>
      </header>
      <div className="doc-filters" role="group" aria-label="Filter documents by status">
        {(['all', 'approved', 'draft', 'retired'] as const).map((f) => (
          <button key={f} type="button" className={filter === f ? 'on' : ''} onClick={() => setFilter(f)}>
            {f === 'all' ? `All ${docs.length}` : `${f[0].toUpperCase()}${f.slice(1)} ${counts[f]}`}
          </button>
        ))}
      </div>
      <div className="tbl-wrap">
        <table className="tbl docs">
          <thead>
            <tr><th>Document</th><th>Type</th><th>Version</th><th>Chunks</th><th>File updated</th><th>Status</th><th /></tr>
          </thead>
          <tbody>
            {shown.map((d) => (
              <tr key={d.source} className={`doc-${d.status}`}>
                <td>
                  <div>{d.title}</div>
                  <div className="muted small-plain">{d.source}{d.note ? ` · ${d.note}` : ''}</div>
                </td>
                <td>{d.category}</td>
                <td>v{d.version}</td>
                <td>{d.chunks}</td>
                <td className="nowrap">{when(d.file_updated_at)}</td>
                <td><span className={`doc-status ${d.status}`}>{d.status}</span></td>
                <td className="nowrap doc-actions">
                  {d.status !== 'approved' && (
                    <button type="button" disabled={busy === d.source} onClick={() => setStatus(d.source, 'approved')}>Approve</button>
                  )}
                  {d.status === 'approved' && (
                    <button type="button" disabled={busy === d.source} onClick={() => setStatus(d.source, 'draft')}>Move to draft</button>
                  )}
                  {d.status !== 'retired' && (
                    <button type="button" className="ghost" disabled={busy === d.source} onClick={() => setStatus(d.source, 'retired')}>Retire</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {hist.length > 0 && (
        <details className="doc-history">
          <summary>Recent content changes ({hist.length})</summary>
          <ul>
            {hist.map((h) => (
              <li key={h.id}><span className="muted">{when(h.created_at)}</span> · {h.source} · <strong>{h.event}</strong>{h.version ? ` (v${h.version})` : ''}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
