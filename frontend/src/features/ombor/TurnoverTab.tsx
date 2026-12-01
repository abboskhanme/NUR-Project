import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { ArrowDownLeft, ArrowUpRight, FileSpreadsheet, Package, Search } from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { downloadFile } from '@/lib/download';
import { formatMoney, formatQty } from '@/lib/format';
import { usePermissions } from '@/lib/permissions';
import Card from '@/components/ui/Card';
import EmptyState from '@/components/ui/EmptyState';
import Select from '@/components/ui/Select';
import { DayHeader, MonthPicker, Sheet, Skeleton } from './ui';
import {
  KIND_LABEL, fmtTotals, monthRange,
  type Movement, type TurnoverReport, type TurnoverRow,
} from './types';

const signed = (n: number, unit?: string) => (n > 0 ? '+' : '') + formatQty(n, unit);

/**
 * Aylanma (oborotka): for every product over the chosen month —
 * boshlang'ich → kirim → chiqim → inventarizatsiya → yakuniy.
 * Tap a product → its kartochka (every movement of the period, by day).
 */
export default function TurnoverTab({ onOpenDoc }: {
  onOpenDoc: (type: 'receipt' | 'issue' | 'count', id: string) => void;
}) {
  const { can } = usePermissions();
  const now = new Date();
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [year, setYear] = useState(now.getFullYear());
  const [scope, setScope] = useState('');
  const [search, setSearch] = useState('');
  const [all, setAll] = useState(false);
  const [card, setCard] = useState<TurnoverRow | null>(null);
  const [from, to] = monthRange(year, month);
  const params = { date_from: from, date_to: to, scope: scope || undefined, include_zero: all || undefined };

  const { data, isLoading } = useQuery<TurnoverReport>({
    queryKey: ['ombor', 'turnover', params],
    queryFn: () => api.get('/ombor/reports/turnover', { params }).then((r) => r.data),
  });
  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data?.rows ?? []).filter((r) => !q || r.name.toLowerCase().includes(q)
      || (r.supplier_name ?? '').toLowerCase().includes(q));
  }, [data, search]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <MonthPicker month={month} year={year} onChange={(m, y) => { setMonth(m); setYear(y); }} />
        <div className="w-36">
          <Select value={scope} onChange={setScope} allowEmpty emptyLabel="Ichki + tashqi" placeholder="Ichki + tashqi"
                  options={[{ value: 'ichki', label: 'Ichki' }, { value: 'tashqi', label: 'Tashqi' }]} />
        </div>
        {can('ombor:export') && (
          <button className="btn-ghost border border-black/10"
                  onClick={() => downloadFile('/ombor/reports/turnover/export.xlsx', `ombor-aylanma-${from}_${to}.xlsx`,
                    { date_from: from, date_to: to, scope: scope || undefined }).catch(() => toast.error('Xatolik'))}>
            <FileSpreadsheet size={16} /> Excel
          </button>
        )}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 sm:gap-3">
        <Total label="Kirim" value={fmtTotals(data?.receipt_total)} cls="text-success" icon={<ArrowDownLeft size={16} />} />
        <Total label="Chiqim" value={fmtTotals(data?.issue_total)} cls="text-danger" icon={<ArrowUpRight size={16} />} />
        <Total label="Inventarizatsiya farqi" value={fmtTotals(data?.adjust_total)} cls="text-warning" icon={<Package size={16} />} />
        <Total label="Davr oxiridagi qoldiq" value={fmtTotals(data?.closing_total)} icon={<Package size={16} />} />
      </div>

      <Card>
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <div className="flex items-center gap-2 flex-1 min-w-[200px] bg-white border border-black/10 rounded-button px-3 py-2">
            <Search size={16} className="text-ink/40" />
            <input placeholder="Mahsulot yoki yetkazib beruvchi..." value={search} onChange={(e) => setSearch(e.target.value)}
                   className="bg-transparent outline-none flex-1 text-sm min-w-0" />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Harakatsizlar ham
          </label>
        </div>
        {isLoading ? <Skeleton /> : rows.length === 0 ? <EmptyState title="Bu davrda harakat yo'q" /> : (
          <>
            {/* Phones/tablets: one card per product */}
            <div className="lg:hidden space-y-2">
              {rows.map((r) => (
                <button key={r.product_id} type="button" onClick={() => setCard(r)}
                        className="w-full text-left rounded-button border border-black/10 p-3 active:bg-black/5">
                  <div className="flex justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-medium truncate">{r.name}</div>
                      <div className="text-xs text-ink-soft truncate">{r.supplier_name} · {r.scope}</div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="font-bold tabular-nums">{formatQty(r.closing, r.unit)}</div>
                      <div className="text-[11px] text-ink-soft">yakuniy</div>
                    </div>
                  </div>
                  <div className="grid grid-cols-4 gap-1 mt-2 text-center text-xs">
                    <Cell label="Bosh." value={formatQty(r.opening)} />
                    <Cell label="Kirim" value={r.receipt ? signed(r.receipt) : '—'} cls="text-success" />
                    <Cell label="Chiqim" value={r.issue ? '−' + formatQty(r.issue) : '—'} cls="text-danger" />
                    <Cell label="Inv." value={r.adjust ? signed(r.adjust) : '—'} cls="text-warning" />
                  </div>
                </button>
              ))}
            </div>
            {/* Desktop: classic oborotka table */}
            <div className="hidden lg:block overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-ink-soft border-b border-black/10">
                  <tr className="text-right">
                    <th className="py-2 pr-3 text-left">Mahsulot</th>
                    <th className="py-2 pr-3">Boshlang'ich</th>
                    <th className="py-2 pr-3 text-success">Kirim</th>
                    <th className="py-2 pr-3 text-danger">Chiqim</th>
                    <th className="py-2 pr-3 text-warning">Inventar.</th>
                    <th className="py-2 pr-3">Yakuniy</th>
                    <th className="py-2 pr-3">Kirim summasi</th>
                    <th className="py-2 pr-3">Chiqim summasi</th>
                    <th className="py-2">Qoldiq summasi</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.product_id} onClick={() => setCard(r)}
                        className="border-b border-black/5 text-right tabular-nums hover:bg-black/5 cursor-pointer">
                      <td className="py-2 pr-3 text-left">
                        <div className="font-medium">{r.name}</div>
                        <div className="text-xs text-ink-soft">{r.supplier_name} · {r.unit}</div>
                      </td>
                      <td className="py-2 pr-3">{formatQty(r.opening)}</td>
                      <td className="py-2 pr-3 text-success font-medium">{r.receipt ? signed(r.receipt) : '—'}</td>
                      <td className="py-2 pr-3 text-danger font-medium">{r.issue ? '−' + formatQty(r.issue) : '—'}</td>
                      <td className="py-2 pr-3 text-warning font-medium">{r.adjust ? signed(r.adjust) : '—'}</td>
                      <td className="py-2 pr-3 font-bold">{formatQty(r.closing)}</td>
                      <td className="py-2 pr-3">{r.receipt_value ? formatMoney(r.receipt_value, r.currency) : '—'}</td>
                      <td className="py-2 pr-3">{r.issue_value ? formatMoney(r.issue_value, r.currency) : '—'}</td>
                      <td className="py-2">{formatMoney(r.closing_value, r.currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>

      {card && <ProductCardModal row={card} from={from} to={to} onClose={() => setCard(null)}
                                 onOpenDoc={(t, id) => { setCard(null); onOpenDoc(t, id); }} />}
    </div>
  );
}

function Total({ label, value, cls, icon }: { label: string; value: string; cls?: string; icon: React.ReactNode }) {
  return (
    <div className="card !p-3 sm:!p-4">
      <div className="flex items-center gap-1.5 text-ink-soft text-[11px] sm:text-xs">
        <span className="text-primary">{icon}</span>{label}
      </div>
      <div className={cn('text-base sm:text-xl font-bold mt-1 break-words', cls)}>{value}</div>
    </div>
  );
}

function Cell({ label, value, cls }: { label: string; value: string; cls?: string }) {
  return (
    <div className="rounded bg-black/[0.03] py-1">
      <div className="text-[10px] text-ink-soft">{label}</div>
      <div className={cn('font-semibold tabular-nums', cls)}>{value}</div>
    </div>
  );
}

/** Mahsulot kartochkasi: every movement of one product in the period, grouped by day. */
export function ProductCardModal({ row, from, to, onClose, onOpenDoc }: {
  row: TurnoverRow; from: string; to: string; onClose: () => void;
  onOpenDoc: (type: 'receipt' | 'issue' | 'count', id: string) => void;
}) {
  const params = { product_id: row.product_id, date_from: from, date_to: to, limit: 5000 };
  const { data = [], isLoading } = useQuery<Movement[]>({
    queryKey: ['ombor', 'movements', params],
    queryFn: () => api.get('/ombor/movements', { params }).then((r) => r.data),
  });
  const days = useMemo(() => {
    const m = new Map<string, Movement[]>();
    for (const x of data) {
      if (!m.has(x.occurred_on)) m.set(x.occurred_on, []);
      m.get(x.occurred_on)!.push(x);
    }
    return [...m.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1));
  }, [data]);

  return (
    <Sheet title={row.name} icon={<Package size={18} />} onClose={onClose} wide>
      <div className="text-xs text-ink-soft">{row.supplier_name} · {row.scope} · {formatMoney(row.unit_price, row.currency)}/{row.unit}</div>
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-center">
        <Cell label="Boshlang'ich" value={formatQty(row.opening, row.unit)} />
        <Cell label="Kirim" value={signed(row.receipt)} cls="text-success" />
        <Cell label="Chiqim" value={'−' + formatQty(row.issue)} cls="text-danger" />
        <Cell label="Inventarizatsiya" value={signed(row.adjust)} cls="text-warning" />
        <div className="col-span-2 sm:col-span-1"><Cell label="Yakuniy" value={formatQty(row.closing, row.unit)} /></div>
      </div>
      {isLoading ? <Skeleton /> : days.length === 0 ? <EmptyState title="Bu davrda harakat yo'q" /> : (
        <div className="space-y-3">
          {days.map(([day, list]) => {
            const net = list.reduce((a, m) => a + m.qty, 0);
            return (
              <section key={day}>
                <DayHeader iso={day}>
                  {list.length} ta harakat · <b className={net < 0 ? 'text-danger' : 'text-success'}>{signed(net, row.unit)}</b>
                  {list[0].balance != null && <> · qoldiq <b className="text-ink">{formatQty(list[0].balance)}</b></>}
                </DayHeader>
                <div className="divide-y divide-black/5">
                  {list.map((m) => (
                    <button key={m.id} type="button" disabled={!m.doc_id || m.doc_type === 'opening'}
                            onClick={() => m.doc_id && m.doc_type !== 'opening' && onOpenDoc(m.doc_type as 'receipt', m.doc_id)}
                            className="w-full text-left py-2 flex items-center justify-between gap-3 hover:bg-black/[0.02]">
                      <div className="min-w-0 text-sm">
                        <div>
                          <span className="font-medium">{KIND_LABEL[m.kind]}</span>
                          {m.doc_code && <span className="text-ink-soft"> · {m.doc_code}</span>}
                        </div>
                        <div className="text-xs text-ink-soft truncate">
                          {new Date(m.created_at).toLocaleTimeString('uz-UZ', { hour: '2-digit', minute: '2-digit' })}
                          {m.employee_name ? ` · 👤 ${m.employee_name}` : ''}{m.created_by_name ? ` · ${m.created_by_name}` : ''}
                        </div>
                      </div>
                      <div className="text-right shrink-0 tabular-nums">
                        <div className={cn('font-bold', m.qty < 0 ? 'text-danger' : 'text-success')}>{signed(m.qty, row.unit)}</div>
                        {m.balance != null && <div className="text-[11px] text-ink-soft">qoldiq {formatQty(m.balance)}</div>}
                      </div>
                    </button>
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </Sheet>
  );
}
