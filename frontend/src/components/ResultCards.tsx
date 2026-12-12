import { useMemo, useState } from 'react'

// Structured results returned with each assistant reply. They are built from our
// data in the backend (never parsed from the model's text), so prices are exact.

export type Flight = {
  id: string; airline: string; flight_no: string; origin: string; origin_code: string; destination: string
  destination_code: string; departure: string; arrival: string; duration: string; duration_min: number
  stops: number; via: string | null; days: string; fare: number; business_fare: number | null; baggage: string
}
export type Train = {
  id: string; train_no: string; name: string; country: string; origin: string; origin_code: string
  destination: string; destination_code: string; departure: string; arrival: string; duration: string
  duration_min: number; days: string; fares: { cls: string; fare: number }[]; fare: number | null; booking_note: string
}
export type Bus = {
  id: string; operator: string; bus_type: string; origin: string; boarding_point: string; destination: string
  drop_point: string; departure: string; arrival: string; duration: string; duration_min: number; days: string
  fare: number; amenities: string[]
}
export type Stay = {
  id: string; name: string; property_type: string; city: string; country: string; area: string; stars: number | null
  rating: number; rooms: { room_type: string; price: number; max_guests: number }[]; fare: number; breakfast: boolean
  free_cancellation: string; amenities: string[]; in_packages: string | null; check_in: string; check_out: string
}
export type Photo = { url: string; author: string; license: string; source: string }

/** Open-licence photos need attribution: a small credit linking to the source page. */
export function PhotoCredit({ p }: { p: Photo }) {
  return (
    <a className="photo-credit" href={p.source} target="_blank" rel="noreferrer" title="Photo source on Wikimedia Commons">
      📷 {p.author} · {p.license}
    </a>
  )
}

function Credits({ photos }: { photos: (Photo | null | undefined)[] }) {
  const seen = new Map<string, Photo>()
  photos.forEach((p) => p && seen.set(p.url, p))
  if (!seen.size) return null
  return (
    <p className="rc-credits">
      Photos (Wikimedia Commons):{' '}
      {[...seen.values()].map((p, i) => (
        <span key={p.url}>
          {i > 0 && ', '}
          <a href={p.source} target="_blank" rel="noreferrer">{p.author}</a> ({p.license})
        </span>
      ))}
    </p>
  )
}

type ComparePkg = {
  id: string; name: string; destination: string; image: string; photo?: Photo | null; price: number; base_price: number; duration: string
  trip_type: string; best_season: string; flights: string; visa: string; hotels: string[]; inclusions: string[]
  departures: string[]
}
type Visa = {
  id: string; destination: string; requirement: string; documents: string[]; fees: string; processing_time: string
  notes: string; packages: { id: string; name: string; visa: string }[]
}
type Itinerary = {
  id: string; name: string; destination: string; nights: number; days_count: number; price: number; image: string
  photo?: Photo | null
  days: { day: number; title: string; details: string; photo?: Photo | null }[]; hotels: string[]; departures: string[]
}
type Web = { id: string; title: string; url: string; site: string; snippet: string }
type Offer = { id: string; title: string; benefit: string; conditions: string; window: string
  status: 'active' | 'upcoming' | 'expired'; saving: number; applies: boolean; why: string }
type Quote = {
  package: { id: string; name: string; destination: string; nights: number; days: number; photo?: Photo | null; image: string }
  adults: number; children: number; assumed: boolean; lines: { label: string; amount: number }[]; subtotal: number
  discount: { title: string; amount: number; conditions: string; why: string } | null
  total: number; per_adult: number; offers: Offer[]; notes: string[]
}

export type Result =
  | { kind: 'flights'; title: string; total: number; items: Flight[] }
  | { kind: 'trains'; title: string; total: number; items: Train[] }
  | { kind: 'buses'; title: string; total: number; items: Bus[] }
  | { kind: 'stays'; title: string; total: number; items: Stay[] }
  | ({ kind: 'visa'; title: string } & Visa)
  | ({ kind: 'itinerary'; title: string } & Itinerary)
  | { kind: 'compare'; title: string; packages: ComparePkg[] }
  | { kind: 'web'; title: string; items: Web[] }
  | ({ kind: 'quote'; title: string } & Quote)

/** What the "Request booking" button sends to the consultant form. */
export type BookingRequest = { summary: string; destination: string }

const inr = (n: number) => '₹' + n.toLocaleString('en-IN')
const fmtDate = (d: string) => new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

function BookButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" className="rc-book" onClick={onClick}>
      Request booking
    </button>
  )
}

function Count({ shown, total }: { shown: number; total: number }) {
  return <span className="rc-count">{total > shown ? `Showing ${shown} of ${total}` : `${total} option${total === 1 ? '' : 's'}`}</span>
}

type SortKey = 'recommended' | 'cheapest' | 'fastest' | 'earliest'
function useSorted<T extends { fare: number | null; duration_min: number; departure: string }>(items: T[], key: SortKey) {
  return useMemo(() => {
    const out = [...items]
    if (key === 'cheapest') out.sort((a, b) => (a.fare ?? 1e12) - (b.fare ?? 1e12))
    if (key === 'fastest') out.sort((a, b) => a.duration_min - b.duration_min)
    if (key === 'earliest') out.sort((a, b) => a.departure.localeCompare(b.departure))
    return out
  }, [items, key])
}

function SortChips({ value, onChange }: { value: SortKey; onChange: (k: SortKey) => void }) {
  return (
    <div className="rc-sort" role="group" aria-label="Sort options">
      {(['recommended', 'cheapest', 'fastest', 'earliest'] as SortKey[]).map((k) => (
        <button key={k} type="button" className={k === value ? 'on' : ''} onClick={() => onChange(k)}>
          {k[0].toUpperCase() + k.slice(1)}
        </button>
      ))}
    </div>
  )
}

function Journey(props: { dep: string; depCode: string; arr: string; arrCode: string; duration: string; mid: string }) {
  const nextDay = props.arr.includes('(+1)')
  return (
    <div className="rc-journey">
      <div className="rc-time">
        <strong>{props.dep}</strong>
        <span>{props.depCode}</span>
      </div>
      <div className="rc-line">
        <span className="rc-dur">{props.duration}</span>
        <span className="rc-bar" aria-hidden />
        <span className="rc-mid">{props.mid}</span>
      </div>
      <div className="rc-time">
        <strong>
          {props.arr.replace(' (+1)', '')}
          {nextDay && <sup>+1</sup>}
        </strong>
        <span>{props.arrCode}</span>
      </div>
    </div>
  )
}

function Logo({ name }: { name: string }) {
  const words = name.split(/\s+/).filter(Boolean)
  const initials = (words.length > 1 ? words.map((w) => w[0]).join('') : name.replace(/[^A-Za-z]/g, '')).slice(0, 2).toUpperCase()
  return <span className="rc-logo" aria-hidden>{initials}</span>
}

// ---------------- flights / trains / buses ----------------

function Flights({ r, onBook }: { r: Extract<Result, { kind: 'flights' }>; onBook: (b: BookingRequest) => void }) {
  const [sort, setSort] = useState<SortKey>('recommended')
  const items = useSorted(r.items, sort)
  const cheapest = Math.min(...r.items.map((f) => f.fare))
  return (
    <Block title={`✈️ ${r.title}`} meta={<Count shown={r.items.length} total={r.total} />} tools={r.items.length > 1 && <SortChips value={sort} onChange={setSort} />}>
      {items.map((f) => (
        <article key={f.id} className="rc-row">
          <div className="rc-carrier">
            <Logo name={f.airline} />
            <div>
              <strong>{f.airline}</strong>
              <span className="muted">{f.flight_no} · {f.days}</span>
            </div>
          </div>
          <Journey dep={f.departure} depCode={f.origin_code} arr={f.arrival} arrCode={f.destination_code} duration={f.duration}
            mid={f.stops === 0 ? 'Non-stop' : `1 stop · ${f.via}`} />
          <div className="rc-price">
            {f.fare === cheapest && r.items.length > 1 && <span className="rc-tag good">Cheapest</span>}
            <strong>{inr(f.fare)}</strong>
            <span className="muted">Economy · {f.baggage}</span>
            <BookButton onClick={() => onBook({ destination: f.destination,
              summary: `Flight ${f.airline} ${f.flight_no}: ${f.origin} ${f.departure} → ${f.destination} ${f.arrival}, economy ${inr(f.fare)}` })} />
          </div>
        </article>
      ))}
      <Footnote />
    </Block>
  )
}

function Trains({ r, onBook }: { r: Extract<Result, { kind: 'trains' }>; onBook: (b: BookingRequest) => void }) {
  const [sort, setSort] = useState<SortKey>('recommended')
  const items = useSorted(r.items, sort)
  return (
    <Block title={`🚆 ${r.title}`} meta={<Count shown={r.items.length} total={r.total} />} tools={r.items.length > 1 && <SortChips value={sort} onChange={setSort} />}>
      {items.map((t) => (
        <article key={t.id} className="rc-row">
          <div className="rc-carrier">
            <Logo name={t.name} />
            <div>
              <strong>{t.name}</strong>
              <span className="muted">#{t.train_no} · {t.days}</span>
            </div>
          </div>
          <Journey dep={t.departure} depCode={t.origin_code} arr={t.arrival} arrCode={t.destination_code} duration={t.duration}
            mid={`${t.origin.split(' (')[0]} → ${t.destination.split(' (')[0]}`} />
          <div className="rc-price">
            <div className="rc-classes">
              {t.fares.map((c) => (
                <span key={c.cls} className="rc-class"><b>{c.cls}</b> {inr(c.fare)}</span>
              ))}
            </div>
            <BookButton onClick={() => onBook({ destination: t.destination,
              summary: `Train ${t.name} (${t.train_no}): ${t.origin} ${t.departure} → ${t.destination} ${t.arrival}` })} />
          </div>
        </article>
      ))}
      <Footnote />
    </Block>
  )
}

function Buses({ r, onBook }: { r: Extract<Result, { kind: 'buses' }>; onBook: (b: BookingRequest) => void }) {
  const [sort, setSort] = useState<SortKey>('recommended')
  const items = useSorted(r.items, sort)
  return (
    <Block title={`🚌 ${r.title}`} meta={<Count shown={r.items.length} total={r.total} />} tools={r.items.length > 1 && <SortChips value={sort} onChange={setSort} />}>
      {items.map((b) => (
        <article key={b.id} className="rc-row">
          <div className="rc-carrier">
            <Logo name={b.operator} />
            <div>
              <strong>{b.operator}</strong>
              <span className="muted">{b.bus_type}</span>
            </div>
          </div>
          <Journey dep={b.departure} depCode={b.boarding_point} arr={b.arrival} arrCode={b.drop_point} duration={b.duration} mid={b.days} />
          <div className="rc-price">
            <strong>{inr(b.fare)}</strong>
            {b.amenities.length > 0 && <span className="muted">{b.amenities.slice(0, 2).join(' · ')}</span>}
            <BookButton onClick={() => onBook({ destination: b.destination,
              summary: `Bus ${b.operator} (${b.bus_type}): ${b.origin} ${b.departure} → ${b.destination} ${b.arrival}, ${inr(b.fare)}` })} />
          </div>
        </article>
      ))}
      <Footnote />
    </Block>
  )
}

// ---------------- stays ----------------

const STAY_ICON: Record<string, string> = {
  Hotel: '🏨', Resort: '🏝️', 'Boutique hotel': '🛎️', 'Heritage hotel': '🏰', 'Villa resort': '🏡', Villa: '🏡',
  Homestay: '🏠', Guesthouse: '🛏️', Farmstay: '🌾', Hostel: '🎒', 'Service apartment': '🏢', Houseboat: '🛶',
}

function Stays({ r, onBook }: { r: Extract<Result, { kind: 'stays' }>; onBook: (b: BookingRequest) => void }) {
  return (
    <Block title={`🛏️ ${r.title}`} meta={<Count shown={r.items.length} total={r.total} />}>
      <div className="rc-stays">
        {r.items.map((s) => (
          <article key={s.id} className="rc-stay">
            <div className={`rc-stay-head t-${s.property_type.split(' ')[0].toLowerCase()}`}>
              <span className="rc-stay-icon" aria-hidden>{STAY_ICON[s.property_type] ?? '🏨'}</span>
              <span className="rc-type">{s.property_type}</span>
              <span className="rc-rating" title="Guest rating out of 5">★ {s.rating.toFixed(1)}</span>
            </div>
            <div className="rc-stay-body">
              <h4>{s.name}</h4>
              <div className="muted small">
                {s.stars ? `${'★'.repeat(s.stars)} · ` : ''}{s.area}, {s.city.split(' (')[0]}
              </div>
              <ul className="rc-rooms">
                {s.rooms.slice(0, 3).map((room) => (
                  <li key={room.room_type}>
                    <span>{room.room_type} <span className="muted">· up to {room.max_guests}</span></span>
                    <b>{inr(room.price)}</b>
                  </li>
                ))}
              </ul>
              <div className="rc-tags">
                {s.breakfast && <span className="rc-tag good">Breakfast</span>}
                {s.free_cancellation !== 'Non-refundable rate' ? <span className="rc-tag good">Free cancellation</span> : <span className="rc-tag">Non-refundable</span>}
                {s.in_packages && <span className="rc-tag">In our packages</span>}
              </div>
              <div className="muted small rc-amen">{s.amenities.slice(0, 3).join(' · ')}</div>
              <div className="rc-stay-foot">
                <span>from <strong>{inr(s.fare)}</strong><span className="muted"> /night</span></span>
                <BookButton onClick={() => onBook({ destination: s.city.split(' (')[0],
                  summary: `Stay: ${s.name} (${s.property_type}), ${s.area}, ${s.city}, from ${inr(s.fare)}/night` })} />
              </div>
            </div>
          </article>
        ))}
      </div>
      <Footnote />
    </Block>
  )
}

// ---------------- comparison ----------------

function Compare({ r, onBook }: { r: Extract<Result, { kind: 'compare' }>; onBook: (b: BookingRequest) => void }) {
  const ps = r.packages
  const cheapest = Math.min(...ps.map((p) => p.price))
  const rows: { label: string; cell: (p: ComparePkg) => React.ReactNode }[] = [
    { label: 'Price (per person, twin)', cell: (p) => <><strong>{inr(p.price)}</strong>{p.price === cheapest && <span className="rc-tag good">Lowest</span>}</> },
    { label: 'Duration', cell: (p) => p.duration },
    { label: 'Best for', cell: (p) => p.trip_type },
    { label: 'Best season', cell: (p) => p.best_season },
    { label: 'Flights', cell: (p) => p.flights },
    { label: 'Visa', cell: (p) => p.visa },
    { label: 'Hotels', cell: (p) => <ul>{p.hotels.map((h) => <li key={h}>{h}</li>)}</ul> },
    { label: 'Highlights', cell: (p) => <ul>{p.inclusions.map((h) => <li key={h}>{h}</li>)}</ul> },
    { label: 'Next departures', cell: (p) => p.departures.map(fmtDate).join(', ') },
  ]
  return (
    <Block title={`⚖️ ${r.title}`}>
      <div className="rc-compare-wrap">
        <table className="rc-compare">
          <thead>
            <tr>
              <th />
              {ps.map((p) => (
                <th key={p.id}>
                  {p.photo && <img className="rc-cmp-img" src={p.photo.url} alt={p.destination} loading="lazy" />}
                  <span>{p.name}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}>
                <th scope="row">{row.label}</th>
                {ps.map((p) => <td key={p.id}>{row.cell(p)}</td>)}
              </tr>
            ))}
            <tr>
              <th />
              {ps.map((p) => (
                <td key={p.id}>
                  <BookButton onClick={() => onBook({ destination: p.destination, summary: `Package ${p.name}, ${inr(p.price)} per person` })} />
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <Credits photos={ps.map((p) => p.photo)} />
    </Block>
  )
}

// ---------------- itinerary ----------------

function ItineraryCard({ r, onBook }: { r: Extract<Result, { kind: 'itinerary' }>; onBook: (b: BookingRequest) => void }) {
  const [all, setAll] = useState(r.days.length <= 5)
  const days = all ? r.days : r.days.slice(0, 4)
  return (
    <Block title={`🗓️ ${r.title}`} meta={<span className="rc-count">{r.nights}N / {r.days_count}D · from {inr(r.price)} pp</span>}>
      {r.photo && (
        <div className="rc-it-hero">
          <img src={r.photo.url} alt={r.destination} loading="lazy" />
          <span>{r.name}</span>
        </div>
      )}
      <ol className="rc-timeline">
        {days.map((d) => (
          <li key={d.day}>
            <span className="rc-daynum">Day {d.day}</span>
            <div className="rc-day-text">
              <strong>{d.title}</strong>
              {d.details && <p className="muted">{d.details}</p>}
            </div>
            {d.photo && d.photo.url !== r.photo?.url && <img className="rc-day-img" src={d.photo.url} alt={d.title} loading="lazy" />}
          </li>
        ))}
      </ol>
      {!all && (
        <button type="button" className="link rc-more" onClick={() => setAll(true)}>
          Show all {r.days.length} days
        </button>
      )}
      <div className="rc-it-foot">
        {r.hotels.length > 0 && (
          <div>
            <h5>Hotels</h5>
            <ul>{r.hotels.map((h) => <li key={h}>{h}</li>)}</ul>
          </div>
        )}
        <div>
          <h5>Departures</h5>
          <div className="rc-tags">{r.departures.map((d) => <span key={d} className="rc-tag">{fmtDate(d)}</span>)}</div>
          <BookButton onClick={() => onBook({ destination: r.destination, summary: `Package ${r.name}, ${inr(r.price)} per person` })} />
        </div>
      </div>
      <Credits photos={[r.photo, ...days.map((d) => (d.photo?.url !== r.photo?.url ? d.photo : null))]} />
    </Block>
  )
}

// ---------------- visa ----------------

function VisaCard({ r }: { r: Extract<Result, { kind: 'visa' }> }) {
  const notNeeded = /not required/i.test(r.requirement)
  return (
    <Block title={`🛂 ${r.title}`}>
      <div className="rc-visa">
        <div className="rc-visa-head">
          <span className={`rc-tag ${notNeeded ? 'good' : 'warn'}`}>{r.requirement}</span>
          <span className="muted small">For Indian passport holders</span>
        </div>
        <ul className="rc-checklist">
          {r.documents.map((d) => (
            <li key={d}><span aria-hidden>☐</span> {d}</li>
          ))}
        </ul>
        <dl className="rc-facts">
          <div><dt>Fees</dt><dd>{r.fees}</dd></div>
          <div><dt>Processing time</dt><dd>{r.processing_time}</dd></div>
        </dl>
        {r.notes && <p className="muted small">ℹ️ {r.notes}</p>}
        {r.packages.length > 0 && (
          <div className="rc-visa-pkgs">
            <h5>On our packages</h5>
            {r.packages.map((p) => (
              <div key={p.id} className="kv"><span>{p.name}</span><span className="muted">{p.visa}</span></div>
            ))}
          </div>
        )}
        <p className="muted small">Rules change; a consultant confirms current requirements before you apply.</p>
      </div>
    </Block>
  )
}

// ---------------- web ----------------

function WebLinks({ r }: { r: Extract<Result, { kind: 'web' }> }) {
  return (
    <Block title={`🌐 ${r.title}`} meta={<span className="rc-count">Not our data · check before you travel</span>}>
      <div className="rc-web">
        {r.items.map((w) => (
          <a key={w.id} href={w.url} target="_blank" rel="noopener noreferrer" className="rc-weblink">
            <span className="rc-site">{w.site}</span>
            <strong>{w.title}</strong>
            {w.snippet && <span className="muted small">{w.snippet}</span>}
          </a>
        ))}
      </div>
    </Block>
  )
}

// ---------------- shared ----------------

function Block({ title, meta, tools, children }: { title: string; meta?: React.ReactNode; tools?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="rc-block">
      <header>
        <h3>{title}</h3>
        {meta}
        {tools}
      </header>
      {children}
    </section>
  )
}

function Footnote() {
  return <p className="rc-foot muted small">Indicative schedules and rates. A travel consultant confirms live availability and books.</p>
}

// ---------------- price quote ----------------

function QuoteCard({ r, onBook }: { r: Extract<Result, { kind: 'quote' }>; onBook: (b: BookingRequest) => void }) {
  const p = r.package
  const who = `${r.adults} adult${r.adults !== 1 ? 's' : ''}${r.children ? `, ${r.children} child${r.children > 1 ? 'ren' : ''}` : ''}`
  return (
    <Block title={`🧾 ${r.title}`} meta={<span className="rc-count">{p.nights}N / {p.days}D · {who}{r.assumed ? ' (assumed)' : ''}</span>}>
      <div className="rc-quote">
        <table className="rc-quote-tbl">
          <tbody>
            {r.lines.map((l) => <tr key={l.label}><td>{l.label}</td><td>{inr(l.amount)}</td></tr>)}
            {r.discount && (
              <tr className="disc">
                <td>{r.discount.title}{r.discount.why && <small> · {r.discount.why}</small>}</td>
                <td>−{inr(r.discount.amount)}</td>
              </tr>
            )}
            <tr className="total"><td>Total</td><td>{inr(r.total)}</td></tr>
            <tr className="per"><td colSpan={2}>{inr(r.per_adult)} per adult</td></tr>
          </tbody>
        </table>
        {r.offers.length > 0 && (
          <div className="rc-offers">
            <h5>Offers for this package</h5>
            <ul>
              {r.offers.map((o) => (
                <li key={o.id}>
                  <span className={`rc-tag ${o.applies ? 'good' : o.status === 'upcoming' ? 'warn' : ''}`}>
                    {o.applies ? (o.saving ? 'Applied' : 'Included') : o.status === 'upcoming' ? 'Upcoming' : 'Not applicable'}
                  </span>{' '}
                  <strong>{o.title}</strong> · {o.benefit}
                  <div className="muted small">{o.why ? `${o.why}. ` : ''}{o.conditions}</div>
                </li>
              ))}
            </ul>
          </div>
        )}
        {r.notes.length > 0 && <ul className="rc-notes muted small">{r.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
        <BookButton onClick={() => onBook({ destination: p.destination,
          summary: `Quote: ${p.name} for ${who}, total ${inr(r.total)}${r.discount ? ` after ${r.discount.title}` : ''}` })} />
      </div>
    </Block>
  )
}

export default function ResultCards({ results, onBook }: { results: Result[]; onBook: (b: BookingRequest) => void }) {
  return (
    <div className="rc">
      {results.map((r, i) => {
        switch (r.kind) {
          case 'flights': return <Flights key={i} r={r} onBook={onBook} />
          case 'trains': return <Trains key={i} r={r} onBook={onBook} />
          case 'buses': return <Buses key={i} r={r} onBook={onBook} />
          case 'stays': return <Stays key={i} r={r} onBook={onBook} />
          case 'compare': return <Compare key={i} r={r} onBook={onBook} />
          case 'itinerary': return <ItineraryCard key={i} r={r} onBook={onBook} />
          case 'visa': return <VisaCard key={i} r={r} />
          case 'web': return <WebLinks key={i} r={r} />
          case 'quote': return <QuoteCard key={i} r={r} onBook={onBook} />
          default: return null
        }
      })}
    </div>
  )
}
