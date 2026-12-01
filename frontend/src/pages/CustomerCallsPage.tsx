import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import toast from 'react-hot-toast';
import {
  FileSpreadsheet, Flame, Hash, PhoneCall, PhoneMissed, PhoneOff, Search, Star,
} from 'lucide-react';

import { api } from '@/api/client';
import { downloadFile } from '@/lib/download';
import { formatDate, formatDateTime, formatPhone } from '@/lib/format';
import { usePermissions } from '@/lib/permissions';
import { cn } from '@/lib/cn';
import Card from '@/components/ui/Card';
import DateInput from '@/components/ui/DateInput';
import EmptyState from '@/components/ui/EmptyState';
import CallResultModal from '@/features/customer-calls/CallResultModal';
import {
  DIRECTION_LABEL, PERIOD_LABEL, SOURCES, SOURCE_BAR, SOURCE_LABEL, STATUSES, STATUS_CLASS,
  STATUS_LABEL, fmtNum, type CallList, type CallRow,
} from '@/features/customer-calls/types';

const pad2 = (n: number) => String(n).padStart(2, '0');
const isoDate = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;

function daysAgo(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return isoDate(d);
}

const QUICK_PERIODS = [
  { days: 7, label: '7 kun' },
  { days: 30, label: '30 kun' },
  { days: 90, label: '3 oy' },
];

/**
 * Mijozlar bilan bog'lanish / Tahlil jadvali.
 * Qozon olgan mijozlar ro'yxati savdodan avtomatik olinadi (har bir qozon — alohida qator);
 * xodim qo'ng'iroq qilib natijani shu yerga yozadi.
 */
export default function CustomerCallsPage() {
  const qc = useQueryClient();
  const { can } = usePermissions();
  const canWrite = can('customer_calls:write');
  const canExport = can('customer_calls:export');

  const [dateFrom, setDateFrom] = useState(daysAgo(30));
  const [dateTo, setDateTo] = useState(isoDate(new Date()));
  const [status, setStatus] = useState('');
  const [source, setSource] = useState('');
  const [rating, setRating] = useState('');
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState<CallRow | null>(null);
  const [exporting, setExporting] = useState(false);

  const params = useMemo(() => ({
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    status: status || undefined,
    source: source || undefined,
    rating: rating || undefined,
    search: search.trim() || undefined,
  }), [dateFrom, dateTo, status, source, rating, search]);

  const { data, isLoading, isError } = useQuery<CallList>({
    queryKey: ['customer-calls', params],
    queryFn: () => api.get('/customer-calls', { params }).then((r) => r.data),
  });
  const rows = data?.items ?? [];
  const s = data?.summary;

  const activeQuick = QUICK_PERIODS.find((p) => dateFrom === daysAgo(p.days) && dateTo === isoDate(new Date()));

  async function exportExcel() {
    setExporting(true);
    try {
      await downloadFile('/customer-calls/export.xlsx', `mijozlar-boglanish-${dateFrom}_${dateTo}.xlsx`, params);
    } catch {
      toast.error('Xatolik yuz berdi');
    } finally {
      setExporting(false);
    }
  }

  const sourceTotal = (s?.sources ?? []).reduce((a, x) => a + x.count, 0);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold">Mijozlar bilan bog'lanish</h1>
          <p className="text-sm text-ink-soft">
            Tahlil jadvali — qozon olgan mijozlarga qo'ng'iroq natijalari
          </p>
        </div>
        {canExport && (
          <button className="btn-ghost disabled:opacity-50" onClick={exportExcel} disabled={exporting}
                  title="Jadvalni Excel ga yuklab olish">
            <FileSpreadsheet size={16} /> Excel
          </button>
        )}
      </div>

      {/* Qisqa statistika — joriy filtrlar bo'yicha */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2 sm:gap-3">
        <Stat icon={<Hash size={18} />} label="Jami qozon" value={s ? String(s.total) : '—'} />
        <Stat icon={<PhoneCall size={18} />} label="Qo'ng'iroq qilingan" accent="text-success"
              value={s ? String(s.called + s.no_answer + s.callback) : '—'}
              sub={s ? `Gaplashildi ${s.called} · ko'tarmadi ${s.no_answer} · qayta ${s.callback}` : undefined} />
        <Stat icon={<PhoneOff size={18} />} label="Qilinmagan" accent="text-warning"
              value={s ? String(s.not_called) : '—'} />
        <Stat icon={<Star size={18} />} label="O'rtacha baho"
              value={s?.avg_rating != null ? `${fmtNum(s.avg_rating, 2)} / 5` : '—'}
              sub={s ? `${s.rated} ta baho` : undefined} />
        <Stat icon={<Flame size={18} />} label="O'rtacha ko'mir rasxodi"
              value={s?.avg_coal_per_day != null ? `${fmtNum(s.avg_coal_per_day)} kg/sutka` : '—'}
              sub={s?.avg_coal_per_month != null
                ? `≈ ${fmtNum(s.avg_coal_per_month, 0)} kg/oy · ${s.coal_reported} ta javob` : undefined} />
      </div>

      <Card title="Qayerdan kelgan">
        {sourceTotal === 0 ? (
          <p className="text-sm text-ink-soft">Hali manba yozilmagan</p>
        ) : (
          <div className="space-y-2">
            {s!.sources.map((x) => {
              const pct = Math.round((x.count / sourceTotal) * 100);
              return (
                <div key={x.key} className="flex items-center gap-3 text-sm">
                  <div className="w-32 shrink-0">{SOURCE_LABEL[x.key] ?? x.key}</div>
                  <div className="flex-1 h-2.5 rounded-full bg-black/5 overflow-hidden">
                    <div className={cn('h-full rounded-full', SOURCE_BAR[x.key] ?? 'bg-primary')}
                         style={{ width: `${pct}%` }} />
                  </div>
                  <div className="w-20 text-right tabular-nums">
                    <span className="font-semibold">{x.count}</span>
                    <span className="text-ink-soft"> · {pct}%</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <Card>
        <div className="flex flex-wrap items-center gap-2 mb-4">
          <div className="flex items-center gap-2 flex-1 min-w-[200px] bg-white border border-black/10 rounded-button px-3 py-1.5">
            <Search size={16} className="text-ink/40" />
            <input placeholder="Mijoz ismi yoki telefon bo'yicha qidirish..." value={search}
                   onChange={(e) => setSearch(e.target.value)}
                   className="bg-transparent outline-none flex-1 text-sm" />
          </div>
          <div className="flex items-center gap-1">
            <DateInput value={dateFrom} onChange={setDateFrom} className="max-w-[130px]" />
            <span className="text-ink-soft">—</span>
            <DateInput value={dateTo} onChange={setDateTo} className="max-w-[130px]" />
          </div>
          <div className="flex gap-1">
            {QUICK_PERIODS.map((p) => (
              <button key={p.days} type="button"
                      onClick={() => { setDateFrom(daysAgo(p.days)); setDateTo(isoDate(new Date())); }}
                      className={cn('btn-action border',
                        activeQuick?.days === p.days ? 'border-primary bg-primary/10 text-primary' : 'border-black/10 hover:bg-black/5')}>
                {p.label}
              </button>
            ))}
          </div>
          <select value={status} onChange={(e) => setStatus(e.target.value)} className="input max-w-[200px]">
            <option value="">Barcha holatlar</option>
            {STATUSES.map((v) => <option key={v} value={v}>{STATUS_LABEL[v]}</option>)}
          </select>
          <select value={source} onChange={(e) => setSource(e.target.value)} className="input max-w-[170px]">
            <option value="">Barcha manbalar</option>
            {SOURCES.map((v) => <option key={v} value={v}>{SOURCE_LABEL[v]}</option>)}
          </select>
          <select value={rating} onChange={(e) => setRating(e.target.value)} className="input max-w-[130px]">
            <option value="">Barcha baho</option>
            {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} ★</option>)}
          </select>
        </div>

        {isLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, i) => <div key={i} className="h-12 rounded-button bg-black/5 animate-pulse" />)}
          </div>
        ) : isError ? (
          <EmptyState title="Yuklab bo'lmadi" description="Sahifani yangilab ko'ring" />
        ) : rows.length === 0 ? (
          <EmptyState title="Qozon olgan mijoz topilmadi" description="Davr yoki filtrlarni o'zgartirib ko'ring" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-ink-soft border-b border-black/5">
                <tr>
                  <th className="py-2 pr-3 whitespace-nowrap">Sana</th>
                  <th className="py-2 pr-3">Mijoz</th>
                  <th className="py-2 pr-3">Manzil</th>
                  <th className="py-2 pr-3">Qozon</th>
                  <th className="py-2 pr-3">Holat</th>
                  <th className="py-2 pr-3">Manba</th>
                  <th className="py-2 pr-3">Baho</th>
                  <th className="py-2 pr-3 whitespace-nowrap">Ko'mir rasxodi</th>
                  <th className="py-2 pr-3">Izoh</th>
                  <th className="py-2 pr-3 whitespace-nowrap">Kim / qachon</th>
                  {canWrite && <th className="py-2" />}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.key}
                      className={cn('border-b border-black/5 align-top', canWrite && 'hover:bg-black/5 cursor-pointer')}
                      onClick={() => canWrite && setEditing(r)}>
                    <td className="py-2 pr-3 whitespace-nowrap">
                      <div>{formatDate(r.order_date)}</div>
                      <Link to={`/orders/${r.order_id}`} onClick={(e) => e.stopPropagation()}
                            className="text-xs text-ink-soft hover:text-primary hover:underline">{r.order_code}</Link>
                    </td>
                    <td className="py-2 pr-3 min-w-[160px]">
                      <div className="font-medium">{r.customer_name}</div>
                      {r.phone && (
                        <a href={`tel:${r.phone}`} onClick={(e) => e.stopPropagation()}
                           className="block text-xs text-primary hover:underline whitespace-nowrap">{formatPhone(r.phone)}</a>
                      )}
                      {r.phone2 && (
                        <a href={`tel:${r.phone2}`} onClick={(e) => e.stopPropagation()}
                           className="block text-xs text-primary hover:underline whitespace-nowrap">{formatPhone(r.phone2)}</a>
                      )}
                    </td>
                    <td className="py-2 pr-3 min-w-[140px] max-w-[220px]">
                      {r.region && <div className="text-xs text-ink-soft">{r.region}</div>}
                      <div className="text-xs">{r.address || (r.region ? '' : '—')}</div>
                    </td>
                    <td className="py-2 pr-3 whitespace-nowrap">
                      <div>{r.product_name}</div>
                      <div className="text-xs text-ink-soft">
                        {[r.bunker_direction ? DIRECTION_LABEL[r.bunker_direction] : null,
                          r.unit_uid ? `ID ${r.unit_uid}` : null,
                          r.units_in_order > 1 ? `${r.unit_no}/${r.units_in_order}` : null]
                          .filter(Boolean).join(' · ')}
                      </div>
                    </td>
                    <td className="py-2 pr-3">
                      <span className={cn('badge whitespace-nowrap', STATUS_CLASS[r.status])}>
                        {r.status === 'no_answer' && <PhoneMissed size={12} className="mr-1" />}
                        {STATUS_LABEL[r.status]}
                      </span>
                    </td>
                    <td className="py-2 pr-3 whitespace-nowrap">{r.source ? SOURCE_LABEL[r.source] : '—'}</td>
                    <td className="py-2 pr-3 whitespace-nowrap">
                      {r.rating ? (
                        <span className="inline-flex items-center gap-0.5 text-amber-500 font-semibold">
                          <Star size={14} className="fill-amber-400 text-amber-400" /> {r.rating}
                        </span>
                      ) : '—'}
                    </td>
                    <td className="py-2 pr-3 min-w-[120px]">
                      {r.coal_amount != null ? (
                        <div className="whitespace-nowrap">
                          {fmtNum(r.coal_amount, 2)} kg {r.coal_period ? PERIOD_LABEL[r.coal_period] : ''}
                        </div>
                      ) : (!r.coal_note && '—')}
                      {r.coal_note && <div className="text-xs text-ink-soft">{r.coal_note}</div>}
                    </td>
                    <td className="py-2 pr-3 min-w-[160px] max-w-[280px] text-xs whitespace-pre-line">{r.note || '—'}</td>
                    <td className="py-2 pr-3 whitespace-nowrap text-xs">
                      {r.called_by_name ? (
                        <>
                          <div>{r.called_by_name}</div>
                          <div className="text-ink-soft">{formatDateTime(r.called_at)}</div>
                        </>
                      ) : '—'}
                    </td>
                    {canWrite && (
                      <td className="py-2 text-right">
                        <button className="btn-action border border-black/10 hover:bg-black/5"
                                onClick={(e) => { e.stopPropagation(); setEditing(r); }}>
                          <PhoneCall size={14} /> Yozish
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {editing && (
        <CallResultModal row={editing} onClose={() => setEditing(null)}
                         onSaved={() => qc.invalidateQueries({ queryKey: ['customer-calls'] })} />
      )}
    </div>
  );
}

function Stat({ icon, label, value, sub, accent }: {
  icon: React.ReactNode; label: string; value: string; sub?: string; accent?: string;
}) {
  return (
    <div className="card !p-3 sm:!p-4">
      <div className="flex items-center gap-1.5 text-ink-soft text-[11px] sm:text-xs">
        <span className="text-primary shrink-0">{icon}</span>
        <span className="truncate">{label}</span>
      </div>
      <div className={'text-xl sm:text-2xl font-bold mt-1 break-words ' + (accent ?? 'text-ink')}>{value}</div>
      {sub && <div className="text-[11px] sm:text-xs text-ink-soft mt-0.5">{sub}</div>}
    </div>
  );
}
