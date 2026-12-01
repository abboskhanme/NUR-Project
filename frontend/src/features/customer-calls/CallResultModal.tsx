import { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { PhoneCall, Star, X } from 'lucide-react';

import { api } from '@/api/client';
import { formatDate, formatDateTime, formatPhone } from '@/lib/format';
import { cn } from '@/lib/cn';
import {
  DIRECTION_LABEL, PERIOD_LABEL, SOURCES, SOURCE_LABEL, STATUSES, STATUS_LABEL,
  type CallRow, type CallSource, type CallStatus, type CoalPeriod,
} from './types';

/** Writes the result of one call (one sold boiler). */
export default function CallResultModal({ row, onClose, onSaved }: {
  row: CallRow;
  onClose: () => void;
  onSaved: () => void;
}) {
  // A fresh row is opened to record a call, so "Qilindi" is the likely answer
  const [status, setStatus] = useState<CallStatus>(row.status === 'not_called' ? 'called' : row.status);
  const [source, setSource] = useState<CallSource | null>(row.source ?? null);
  const [rating, setRating] = useState<number | null>(row.rating ?? null);
  const [coal, setCoal] = useState(row.coal_amount != null ? String(Number(row.coal_amount)) : '');
  const [period, setPeriod] = useState<CoalPeriod>(row.coal_period ?? 'day');
  const [coalNote, setCoalNote] = useState(row.coal_note ?? '');
  const [note, setNote] = useState(row.note ?? '');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onClose]);

  async function save() {
    const raw = coal.trim().replace(',', '.');
    const amount = raw ? Number(raw) : null;
    if (amount != null && (Number.isNaN(amount) || amount < 0)) {
      toast.error("Ko'mir miqdori noto'g'ri");
      return;
    }
    setSaving(true);
    try {
      await api.put(`/customer-calls/${row.order_id}/${row.unit_no}`, {
        status,
        source,
        rating,
        coal_amount: amount || null,
        coal_period: amount ? period : null,
        coal_note: coalNote.trim() || null,
        note: note.trim() || null,
      });
      toast.success('Saqlandi');
      onSaved();
      onClose();
    } catch (e: any) {
      toast.error(e?.response?.data?.detail || 'Xatolik yuz berdi');
    } finally {
      setSaving(false);
    }
  }

  const direction = row.bunker_direction ? DIRECTION_LABEL[row.bunker_direction] : null;

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div className="bg-card rounded-lg shadow-xl w-full max-w-lg max-h-[92vh] overflow-y-auto"
           onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-black/5">
          <h3 className="font-semibold text-base flex items-center gap-2">
            <PhoneCall size={18} className="text-primary" /> Qo'ng'iroq natijasi
          </h3>
          <button onClick={onClose} className="p-1 rounded hover:bg-black/5 text-ink/50"><X size={18} /></button>
        </div>

        <div className="px-5 py-4 space-y-4">
          <div className="rounded-button bg-black/[0.03] px-3 py-2 text-sm">
            <div className="font-semibold">{row.customer_name}</div>
            <div className="flex flex-wrap gap-x-3 text-ink-soft">
              {row.phone && <a href={`tel:${row.phone}`} className="text-primary hover:underline">{formatPhone(row.phone)}</a>}
              {row.phone2 && <a href={`tel:${row.phone2}`} className="text-primary hover:underline">{formatPhone(row.phone2)}</a>}
            </div>
            <div className="text-ink-soft mt-0.5">
              {row.product_name}{direction ? ` · ${direction}` : ''}
              {row.units_in_order > 1 ? ` · ${row.unit_no}/${row.units_in_order}` : ''}
              {' · '}{formatDate(row.order_date)} · {row.order_code}
            </div>
          </div>

          <div>
            <label className="text-xs text-ink-soft">Holat</label>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 mt-1">
              {STATUSES.map((s) => (
                <button key={s} type="button" onClick={() => setStatus(s)}
                        className={cn('rounded-button border px-2 py-1.5 text-xs font-medium',
                          status === s ? 'border-primary bg-primary text-white' : 'border-black/10 hover:bg-black/5')}>
                  {STATUS_LABEL[s]}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="text-xs text-ink-soft">Qayerdan kelgan</label>
            <div className="flex flex-wrap gap-1.5 mt-1">
              {SOURCES.map((s) => (
                <button key={s} type="button" onClick={() => setSource(source === s ? null : s)}
                        className={cn('rounded-full border px-3 py-1 text-xs font-medium',
                          source === s ? 'border-primary bg-primary text-white' : 'border-black/10 hover:bg-black/5')}>
                  {SOURCE_LABEL[s]}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="text-xs text-ink-soft">Qozonga baho</label>
            <div className="flex items-center gap-1 mt-1">
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} type="button" title={`${n}`}
                        onClick={() => setRating(rating === n ? null : n)}
                        className="p-0.5">
                  <Star size={26} className={cn(rating != null && n <= rating
                    ? 'fill-amber-400 text-amber-400' : 'text-black/20')} />
                </button>
              ))}
              <span className="text-sm text-ink-soft ml-2">{rating ? `${rating} / 5` : 'baholanmagan'}</span>
            </div>
          </div>

          <div>
            <label className="text-xs text-ink-soft">Ko'mir rasxodi</label>
            <div className="flex items-center gap-2 mt-1">
              <input className="input !w-28" inputMode="decimal" placeholder="masalan 20"
                     value={coal} onChange={(e) => setCoal(e.target.value.replace(/[^\d.,]/g, ''))} />
              <span className="text-sm text-ink-soft">kg</span>
              <select className="input !w-auto" value={period} onChange={(e) => setPeriod(e.target.value as CoalPeriod)}>
                <option value="day">{PERIOD_LABEL.day}</option>
                <option value="month">{PERIOD_LABEL.month}</option>
              </select>
            </div>
            <input className="input mt-2" placeholder="Ko'mir bo'yicha izoh (masalan: qattiq sovuqda 2 qop)"
                   value={coalNote} onChange={(e) => setCoalNote(e.target.value)} />
          </div>

          <div>
            <label className="text-xs text-ink-soft">Izoh</label>
            <textarea className="input mt-1 min-h-[80px]" value={note}
                      onChange={(e) => setNote(e.target.value)} placeholder="Mijoz nima dedi..." />
          </div>

          {row.called_by_name && (
            <p className="text-xs text-ink-soft">
              Oxirgi marta: {row.called_by_name}
              {row.called_at ? ` · ${formatDateTime(row.called_at)}` : ''}
            </p>
          )}
        </div>

        <div className="flex justify-end gap-2 px-5 py-3 border-t border-black/5">
          <button className="btn-ghost" onClick={onClose}>Bekor qilish</button>
          <button className="btn-primary" onClick={save} disabled={saving}>
            {saving ? 'Saqlanmoqda...' : 'Saqlash'}
          </button>
        </div>
      </div>
    </div>
  );
}
