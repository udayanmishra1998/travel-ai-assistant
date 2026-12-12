import { useState } from 'react'

export type Prefill = { destination?: string; travel_month?: string; budget?: number | null; notes?: string }

type Props = {
  conversationId: string
  reason: string
  message: string
  prefill?: Prefill
  onDone: (name: string) => void
  onCancel?: () => void
}

export default function LeadForm({ conversationId, reason, message, prefill, onDone, onCancel }: Props) {
  const [form, setForm] = useState({
    name: '',
    phone: '',
    email: '',
    preferred_time: 'Anytime',
    destination: prefill?.destination ?? '',
    travel_month: prefill?.travel_month ?? '',
    travellers: '2',
    notes: prefill?.notes ?? '',
  })
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [k]: e.target.value })

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(null)
    try {
      const r = await fetch('/api/leads', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...form,
          email: form.email || null,
          travellers: form.travellers ? Number(form.travellers) : null,
          budget: prefill?.budget ?? null,
          conversation_id: conversationId,
          reason,
        }),
      })
      if (!r.ok) {
        const d = await r.json()
        const msg = Array.isArray(d.detail) ? d.detail.map((x: { msg: string }) => x.msg.replace('Value error, ', '')).join('. ') : d.detail
        throw new Error(msg)
      }
      onDone(form.name.split(' ')[0])
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="lead" onSubmit={submit}>
      <div className="lead-head">
        <strong>Talk to a travel consultant</strong>
        <span className="muted">{message}</span>
      </div>
      <div className="lead-grid">
        <label>
          Name*
          <input required value={form.name} onChange={set('name')} autoComplete="name" />
        </label>
        <label>
          Phone*
          <input required value={form.phone} onChange={set('phone')} placeholder="+91 98xxx xxxxx" autoComplete="tel" inputMode="tel" />
        </label>
        <label>
          Email
          <input type="email" value={form.email} onChange={set('email')} autoComplete="email" />
        </label>
        <label>
          Best time to call
          <select value={form.preferred_time} onChange={set('preferred_time')}>
            <option>Anytime</option>
            <option>Morning (9–12)</option>
            <option>Afternoon (12–4)</option>
            <option>Evening (4–8)</option>
          </select>
        </label>
        <label>
          Destination
          <input value={form.destination} onChange={set('destination')} />
        </label>
        <label>
          Travel month
          <input value={form.travel_month} onChange={set('travel_month')} />
        </label>
        <label>
          Travellers
          <input type="number" min={1} max={50} value={form.travellers} onChange={set('travellers')} />
        </label>
        <label className="full">
          Anything else?
          <textarea rows={2} value={form.notes} onChange={set('notes')} />
        </label>
      </div>
      {error && <div className="lead-error">{error}</div>}
      <div className="lead-actions">
        {onCancel && (
          <button type="button" className="ghost" onClick={onCancel}>
            Not now
          </button>
        )}
        <button disabled={saving}>{saving ? 'Sending…' : 'Request a call back'}</button>
      </div>
    </form>
  )
}
