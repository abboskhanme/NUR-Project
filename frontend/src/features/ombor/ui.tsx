// Shared mobile-first building blocks for the Kirim-chiqim page.
import { ReactNode, useEffect, useRef, useState } from 'react';
import toast from 'react-hot-toast';
import {
  CalendarDays, Camera, ChevronLeft, ChevronRight, Minus, Paperclip, Plus, Trash2, X,
} from 'lucide-react';

import { cn } from '@/lib/cn';
import Select from '@/components/ui/Select';
import { formatQty } from '@/lib/format';
import {
  ATTACH_ACCEPT, MONTHS, STATUS_META, addDays, dayBadge, dayTitle, isoDate, type StockRow,
} from './types';

// ---------------------------------------------------------------------------
// Layers: every open sheet/viewer owns one browser-history entry, so the phone's
// back gesture closes the TOP layer instead of leaving the page; Esc does the same.
interface Layer { key: string; request: () => void }
const layers: Layer[] = [];
let skipPops = 0;
let listening = false;
let seq = 0;

function onPop() {
  if (skipPops > 0) { skipPops -= 1; return; }
  const top = layers[layers.length - 1];
  if (!top) return;
  // The browser already removed our entry — put it back until the close is allowed.
  window.history.pushState({ omborLayer: top.key }, '');
  top.request();
}

/** Registers a modal layer. `requestClose` may refuse (unsaved data / saving). */
export function useLayer(requestClose: () => void) {
  const ref = useRef(requestClose);
  ref.current = requestClose;
  useEffect(() => {
    const layer: Layer = { key: `l${++seq}`, request: () => ref.current() };
    layers.push(layer);
    if (!listening) { window.addEventListener('popstate', onPop); listening = true; }
    // Push on the next tick: React StrictMode mounts → unmounts → mounts at once,
    // and a push/back pair in between would desynchronise the history.
    let pushed = false;
    const t = window.setTimeout(() => {
      window.history.pushState({ omborLayer: layer.key }, '');
      pushed = true;
    }, 0);
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && layers[layers.length - 1] === layer) layer.request();
    };
    window.addEventListener('keydown', esc);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      window.clearTimeout(t);
      window.removeEventListener('keydown', esc);
      layers.splice(layers.indexOf(layer), 1);
      if (pushed && window.history.state?.omborLayer === layer.key) { skipPops += 1; window.history.back(); }
      if (layers.length === 0) document.body.style.overflow = prev || '';
    };
  }, []);
}

/**
 * Full-screen sheet on phones, centred dialog from `sm` up. Footer sticks to the bottom.
 * `dirty` — closing (X, backdrop, Esc, back gesture) asks first; `busy` — cannot close.
 */
export function Sheet({ title, icon, onClose, children, footer, wide, dirty, busy }: {
  title: ReactNode;
  icon?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
  dirty?: boolean;
  busy?: boolean;
}) {
  const [asking, setAsking] = useState(false);
  const state = useRef({ dirty, busy });
  state.current = { dirty, busy };
  const request = () => {
    if (state.current.busy) { toast('Saqlanmoqda — biroz kuting'); return; }
    if (state.current.dirty) { setAsking(true); return; }
    onClose();
  };
  useLayer(request);

  return (
    <div className="fixed inset-0 z-[60] flex items-stretch sm:items-center justify-center bg-black/40 sm:p-4"
         onClick={request}>
      <div className={cn(
        'relative bg-card shadow-xl w-full flex flex-col h-[100dvh] sm:h-auto sm:max-h-[92vh] sm:rounded-lg',
        wide ? 'sm:max-w-4xl' : 'sm:max-w-2xl',
      )} onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between gap-2 px-4 sm:px-5 py-3 border-b border-black/5 shrink-0">
          <h3 className="font-semibold text-base flex items-center gap-2 min-w-0">
            {icon && <span className="text-primary shrink-0">{icon}</span>}
            <span className="truncate">{title}</span>
          </h3>
          <button onClick={request} className="p-2 -mr-2 rounded hover:bg-black/5 text-ink/50" aria-label="Yopish">
            <X size={20} />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-4 sm:px-5 py-4 space-y-4">{children}</div>
        {footer && (
          <div className="shrink-0 border-t border-black/5 px-4 sm:px-5 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] flex flex-wrap gap-2 justify-end bg-card sm:rounded-b-lg">
            {footer}
          </div>
        )}
        {asking && (
          <div className="absolute inset-0 z-10 bg-black/40 flex items-center justify-center p-4 sm:rounded-lg">
            <div className="bg-card rounded-card shadow-xl p-4 w-full max-w-sm space-y-3">
              <div className="font-semibold">Oyna yopilsinmi?</div>
              <p className="text-sm text-ink-soft">Kiritilgan ma'lumotlar va olingan rasmlar saqlanmaydi.</p>
              <div className="flex gap-2 justify-end">
                <button className="btn-primary" onClick={() => setAsking(false)}>Davom etish</button>
                <button className="btn-ghost text-danger border border-danger/30" onClick={() => { setAsking(false); onClose(); }}>
                  Yopish
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <div>
      <label className="text-xs text-ink-soft">{label}</label>
      <div className="mt-1">{children}</div>
      {hint && <div className="text-[11px] text-ink-soft mt-1">{hint}</div>}
    </div>
  );
}

/** Big touch-friendly quantity input with −/+ buttons. */
export function QtyInput({ value, onChange, invalid, unit, step = 1 }: {
  value: string;
  onChange: (v: string) => void;
  invalid?: boolean;
  unit?: string;
  step?: number;
}) {
  const n = Number(value.replace(',', '.')) || 0;
  const bump = (d: number) => onChange(String(Math.max(0, Math.round((n + d) * 1000) / 1000)));
  return (
    <div className="flex items-center gap-1">
      <button type="button" onClick={() => bump(-step)}
              className="h-10 w-10 shrink-0 rounded-button border border-black/10 flex items-center justify-center hover:bg-black/5 active:bg-black/10">
        <Minus size={16} />
      </button>
      <input inputMode="decimal" value={value}
             onChange={(e) => onChange(e.target.value.replace(/[^\d.,]/g, ''))}
             onFocus={(e) => e.target.select()}
             className={cn('input !h-10 text-center font-semibold tabular-nums min-w-0 flex-1',
               invalid && '!border-danger')} />
      <button type="button" onClick={() => bump(step)}
              className="h-10 w-10 shrink-0 rounded-button border border-black/10 flex items-center justify-center hover:bg-black/5 active:bg-black/10">
        <Plus size={16} />
      </button>
      {unit && <span className="text-xs text-ink-soft shrink-0 max-w-[72px] truncate">{unit}</span>}
    </div>
  );
}

export function ProductSelect({ value, onChange, products, showStock = true, invalid }: {
  value: string;
  onChange: (v: string) => void;
  products: StockRow[];
  showStock?: boolean;
  invalid?: boolean;
}) {
  return (
    <Select value={value} onChange={onChange} invalid={invalid} searchable placeholder="Mahsulotni tanlang"
            options={products.map((p) => ({
              value: p.product_id,
              label: showStock ? `${p.name} — ${formatQty(p.qty, p.unit)}` : p.name,
            }))} />
  );
}

export function StatusBadge({ status }: { status: StockRow['status'] }) {
  const m = STATUS_META[status];
  return <span className={cn('badge whitespace-nowrap', m.cls)}>{m.label}</span>;
}

/** Choose files or take a photo with the phone camera. */
export function AttachPicker({ files, onChange }: { files: File[]; onChange: (f: File[]) => void }) {
  const cam = useRef<HTMLInputElement>(null);
  const pick = useRef<HTMLInputElement>(null);
  const add = (list: FileList | null) => {
    if (list?.length) onChange([...files, ...Array.from(list)]);
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-ghost border border-black/10" onClick={() => cam.current?.click()}>
          <Camera size={16} /> Rasmga olish
        </button>
        <button type="button" className="btn-ghost border border-black/10" onClick={() => pick.current?.click()}>
          <Paperclip size={16} /> Fayl tanlash
        </button>
        <input ref={cam} type="file" accept="image/*" capture="environment" className="hidden"
               onChange={(e) => { add(e.target.files); e.target.value = ''; }} />
        <input ref={pick} type="file" accept={ATTACH_ACCEPT} multiple className="hidden"
               onChange={(e) => { add(e.target.files); e.target.value = ''; }} />
      </div>
      {files.length > 0 && (
        <ul className="space-y-1">
          {files.map((f, i) => (
            <li key={i} className="flex items-center gap-2 text-sm rounded-button bg-black/[0.03] px-2 py-1.5">
              <Paperclip size={14} className="text-ink-soft shrink-0" />
              <span className="truncate flex-1">{f.name}</span>
              <span className="text-xs text-ink-soft shrink-0">{Math.round(f.size / 1024)} KB</span>
              <button type="button" className="p-1 text-danger" onClick={() => onChange(files.filter((_, j) => j !== i))}>
                <Trash2 size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Horizontal, scrollable pill tabs — fit on a phone. */
export function Pills<T extends string>({ value, onChange, items }: {
  value: T;
  onChange: (v: T) => void;
  items: { key: T; label: ReactNode; badge?: number }[];
}) {
  return (
    <div className="flex gap-1.5 overflow-x-auto no-scrollbar-x -mx-1 px-1 pb-1">
      {items.map((it) => (
        <button key={it.key} type="button" onClick={() => onChange(it.key)}
                className={cn('shrink-0 rounded-full border px-3.5 py-1.5 text-sm font-medium flex items-center gap-1.5',
                  value === it.key ? 'border-primary bg-primary text-white' : 'border-black/10 hover:bg-black/5')}>
          {it.label}
          {!!it.badge && (
            <span className={cn('min-w-[18px] h-[18px] px-1 rounded-full text-[11px] leading-[18px] text-center',
              value === it.key ? 'bg-white/25' : 'bg-danger text-white')}>{it.badge}</span>
          )}
        </button>
      ))}
    </div>
  );
}

export function Stat({ icon, label, value, sub, accent, onClick }: {
  icon: ReactNode; label: string; value: string; sub?: string; accent?: string; onClick?: () => void;
}) {
  return (
    <div className={cn('card !p-3 sm:!p-4', onClick && 'cursor-pointer hover:ring-1 hover:ring-primary/30')}
         onClick={onClick}>
      <div className="flex items-center gap-1.5 text-ink-soft text-[11px] sm:text-xs">
        <span className="text-primary shrink-0">{icon}</span>
        <span className="truncate">{label}</span>
      </div>
      <div className={'text-lg sm:text-2xl font-bold mt-1 break-words ' + (accent ?? 'text-ink')}>{value}</div>
      {sub && <div className="text-[11px] sm:text-xs text-ink-soft mt-0.5">{sub}</div>}
    </div>
  );
}

export function Skeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2">
      {Array.from({ length: rows }).map((_, i) => <div key={i} className="h-14 rounded-button bg-black/5 animate-pulse" />)}
    </div>
  );
}

/** Month + year picker, same idea as the Sotuv page (0 = whole year). */
export function MonthPicker({ month, year, onChange }: {
  month: number; year: number; onChange: (month: number, year: number) => void;
}) {
  const now = new Date();
  const years = Array.from({ length: 4 }, (_, i) => now.getFullYear() - i);
  const step = (d: number) => {
    if (month === 0) return onChange(0, year + d);
    let m = month + d;
    let y = year;
    if (m < 1) { m = 12; y -= 1; }
    if (m > 12) { m = 1; y += 1; }
    onChange(m, y);
  };
  const atNow = month === now.getMonth() + 1 && year === now.getFullYear();
  return (
    <div className="flex items-center gap-1">
      <button type="button" onClick={() => step(-1)} className="h-10 w-10 rounded-button border border-black/10 hover:bg-black/5 flex items-center justify-center" aria-label="Oldingi">
        <ChevronLeft size={16} />
      </button>
      <select value={month} onChange={(e) => onChange(Number(e.target.value), year)} className="input !h-10 !w-auto">
        <option value={0}>Butun yil</option>
        {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
      </select>
      <select value={year} onChange={(e) => onChange(month, Number(e.target.value))} className="input !h-10 !w-auto">
        {years.map((y) => <option key={y} value={y}>{y}</option>)}
      </select>
      <button type="button" onClick={() => step(1)} disabled={atNow} className="h-10 w-10 rounded-button border border-black/10 hover:bg-black/5 flex items-center justify-center disabled:opacity-30" aria-label="Keyingi">
        <ChevronRight size={16} />
      </button>
    </div>
  );
}

/** ‹ day › navigator with a native date input in the middle. */
export function DayPicker({ value, onChange }: { value: string; onChange: (iso: string) => void }) {
  const today = isoDate(new Date());
  return (
    <div className="flex items-center gap-1">
      <button type="button" onClick={() => onChange(addDays(value, -1))} className="h-10 w-10 shrink-0 rounded-button border border-black/10 hover:bg-black/5 flex items-center justify-center" aria-label="Oldingi kun">
        <ChevronLeft size={18} />
      </button>
      <input type="date" value={value} max={today} onChange={(e) => e.target.value && onChange(e.target.value)}
             className="input !h-10 text-center font-medium min-w-0 flex-1 sm:flex-none sm:!w-44" />
      <button type="button" onClick={() => onChange(addDays(value, 1))} disabled={value >= today}
              className="h-10 w-10 shrink-0 rounded-button border border-black/10 hover:bg-black/5 flex items-center justify-center disabled:opacity-30" aria-label="Keyingi kun">
        <ChevronRight size={18} />
      </button>
      {value !== today && (
        <button type="button" onClick={() => onChange(today)} className="btn-action border border-black/10 h-10 shrink-0">Bugun</button>
      )}
    </div>
  );
}

/** Sticky day header used by every day-grouped list. */
export function DayHeader({ iso, children }: { iso: string; children?: ReactNode }) {
  const badge = dayBadge(iso);
  return (
    <div className="sticky top-0 z-[1] -mx-4 sm:-mx-5 px-4 sm:px-5 py-2 bg-card/95 backdrop-blur border-b border-black/5 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
      <div className="flex items-center gap-2 font-semibold text-sm">
        <CalendarDays size={15} className="text-primary" />
        {dayTitle(iso)}
        {badge && <span className="badge bg-primary/10 text-primary">{badge}</span>}
      </div>
      <div className="text-xs text-ink-soft">{children}</div>
    </div>
  );
}

/** One slim card with a few figures side by side — instead of a pile of stat cards. */
export function SummaryBar({ items }: {
  items: { label: string; value: ReactNode; sub?: ReactNode; cls?: string }[];
}) {
  return (
    <div className="card !p-0 grid divide-x divide-black/5" style={{ gridTemplateColumns: `repeat(${items.length}, minmax(0, 1fr))` }}>
      {items.map((it) => (
        <div key={it.label} className="px-3 py-2.5 sm:px-4 sm:py-3 min-w-0">
          <div className="text-[11px] sm:text-xs text-ink-soft truncate">{it.label}</div>
          <div className={cn('text-base sm:text-xl font-bold leading-tight break-words', it.cls)}>{it.value}</div>
          {it.sub && <div className="text-[10px] sm:text-xs text-ink-soft break-words">{it.sub}</div>}
        </div>
      ))}
    </div>
  );
}
