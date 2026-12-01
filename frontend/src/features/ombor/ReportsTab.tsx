import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { FileSpreadsheet, Link2 } from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { downloadFile } from '@/lib/download';
import { formatDate, formatDateTime, formatMoney, formatQty } from '@/lib/format';
import { usePermissions } from '@/lib/permissions';
import Card from '@/components/ui/Card';
import DateInput from '@/components/ui/DateInput';
import EmptyState from '@/components/ui/EmptyState';
import Select from '@/components/ui/Select';
import { Pills, Skeleton } from './ui';
import {
  KIND_LABEL, daysAgo, errMsg, fmtTotals, isoDate,
  type CurrencyAmount, type LookupItem, type Movement, type PendingLoad, type StockRow,
} from './types';

type Sub = 'moves' | 'employees' | 'norm' | 'shortage' | 'reconcile';

const QUICK = [{ d: 7, l: '7 kun' }, { d: 30, l: '30 kun' }, { d: 90, l: '3 oy' }];

function Period({ from, to, setFrom, setTo }: {
  from: string; to: string; setFrom: (v: string) => void; setTo: (v: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex items-center gap-1">
        <DateInput value={from} onChange={setFrom} className="max-w-[130px]" />
        <span className="text-ink-soft">—</span>
        <DateInput value={to} onChange={setTo} className="max-w-[130px]" />
      </div>
      <div className="flex gap-1">
        {QUICK.map((q) => (
          <button key={q.d} type="button" onClick={() => { setFrom(daysAgo(q.d)); setTo(isoDate(new Date())); }}
                  className={cn('btn-action border', from === daysAgo(q.d) && to === isoDate(new Date())
                    ? 'border-primary bg-primary/10 text-primary' : 'border-black/10 hover:bg-black/5')}>
            {q.l}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function ReportsTab({ products, onOpenDoc, showReconcile }: {
  products: StockRow[];
  onOpenDoc: (type: 'receipt' | 'issue' | 'count', id: string) => void;
  showReconcile?: boolean;   // only meaningful with the Ta'minot → pending-load flow
}) {
  const [sub, setSub] = useState<Sub>('moves');
  const [from, setFrom] = useState(daysAgo(30));
  const [to, setTo] = useState(isoDate(new Date()));
  const period = { date_from: from || undefined, date_to: to || undefined };

  return (
    <div className="space-y-3">
      <Pills value={sub} onChange={setSub} items={[
        { key: 'moves', label: 'Harakatlar' },
        { key: 'employees', label: "Xodimlar bo'yicha" },
        { key: 'norm', label: 'Norma vs fakt' },
        { key: 'shortage', label: 'Kamomad' },
        ...(showReconcile ? [{ key: 'reconcile' as Sub, label: "Ta'minot ↔ Ombor" }] : []),
      ]} />
      <Period from={from} to={to} setFrom={setFrom} setTo={setTo} />
      {sub === 'moves' && <Moves products={products} period={period} onOpenDoc={onOpenDoc} />}
      {sub === 'employees' && <Employees period={period} />}
      {sub === 'norm' && <Norm period={period} products={products} />}
      {sub === 'shortage' && <Shortage period={period} onOpenDoc={onOpenDoc} />}
      {sub === 'reconcile' && <Reconcile period={period} />}
    </div>
  );
}

type P = { date_from?: string; date_to?: string };

// ---------------------------------------------------------------------------
function Moves({ products, period, onOpenDoc }: {
  products: StockRow[]; period: P;
  onOpenDoc: (type: 'receipt' | 'issue' | 'count', id: string) => void;
}) {
  const { can } = usePermissions();
  const [productId, setProductId] = useState('');
  const [kind, setKind] = useState('');
  const [employeeId, setEmployeeId] = useState('');
  const { data: employees = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'employees'],
    queryFn: () => api.get('/ombor/lookups/employees').then((r) => r.data),
  });
  const params = { ...period, product_id: productId || undefined, kind: kind || undefined, employee_id: employeeId || undefined };
  const { data = [], isLoading } = useQuery<Movement[]>({
    queryKey: ['ombor', 'movements', params],
    queryFn: () => api.get('/ombor/movements', { params }).then((r) => r.data),
  });

  const open = (m: Movement) => {
    if (m.doc_id && (m.doc_type === 'receipt' || m.doc_type === 'issue' || m.doc_type === 'count')) onOpenDoc(m.doc_type, m.doc_id);
  };

  return (
    <Card>
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 mb-3">
        <div className="sm:col-span-2">
          <Select value={productId} onChange={setProductId} allowEmpty emptyLabel="Barcha mahsulotlar" placeholder="Barcha mahsulotlar" searchable
                  options={products.map((p) => ({ value: p.product_id, label: p.name }))} />
        </div>
        <Select value={kind} onChange={setKind} allowEmpty emptyLabel="Barcha turlar" placeholder="Barcha turlar"
                options={Object.entries(KIND_LABEL).map(([v, l]) => ({ value: v, label: l }))} />
        <Select value={employeeId} onChange={setEmployeeId} allowEmpty emptyLabel="Barcha xodimlar" placeholder="Barcha xodimlar" searchable
                options={employees.map((e) => ({ value: e.id, label: e.label }))} />
      </div>
      {can('ombor:export') && (
        <button className="btn-ghost border border-black/10 mb-3"
                onClick={() => downloadFile('/ombor/movements/export.xlsx', 'ombor-harakatlar.xlsx', params).catch(() => toast.error('Xatolik'))}>
          <FileSpreadsheet size={16} /> Excel
        </button>
      )}
      {productId && <p className="text-xs text-ink-soft mb-2">Bitta mahsulot tanlanganda har qator yonida shu paytdagi qoldiq ko'rsatiladi.</p>}
      {isLoading ? <Skeleton /> : data.length === 0 ? <EmptyState title="Harakat yo'q" /> : (
        <>
          <div className="md:hidden space-y-2">
            {data.map((m) => (
              <button key={m.id} type="button" onClick={() => open(m)}
                      className="w-full text-left rounded-button border border-black/10 p-3 text-sm">
                <div className="flex justify-between gap-2">
                  <span className="font-medium">{m.product_name}</span>
                  <span className={cn('font-bold tabular-nums whitespace-nowrap', m.qty < 0 ? 'text-danger' : 'text-success')}>
                    {m.qty > 0 ? '+' : ''}{formatQty(m.qty, m.unit)}
                  </span>
                </div>
                <div className="text-xs text-ink-soft mt-1 flex flex-wrap gap-x-3">
                  <span>{KIND_LABEL[m.kind]} {m.doc_code}</span>
                  <span>{formatDateTime(m.created_at)}</span>
                  {m.employee_name && <span>👤 {m.employee_name}</span>}
                  {m.balance != null && <span>Qoldiq: <b className="text-ink">{formatQty(m.balance)}</b></span>}
                </div>
              </button>
            ))}
          </div>
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-ink-soft border-b border-black/5">
                <tr>
                  <th className="py-2 pr-3">Vaqt</th><th className="py-2 pr-3">Hujjat</th>
                  <th className="py-2 pr-3">Mahsulot</th><th className="py-2 pr-3 text-right">Miqdor</th>
                  {productId && <th className="py-2 pr-3 text-right">Qoldiq</th>}
                  <th className="py-2 pr-3">Xodim</th><th className="py-2 pr-3">Kiritdi</th>
                  <th className="py-2 text-right">Qiymat</th>
                </tr>
              </thead>
              <tbody>
                {data.map((m) => (
                  <tr key={m.id} className={cn('border-b border-black/5', m.doc_id && 'hover:bg-black/5 cursor-pointer')}
                      onClick={() => open(m)}>
                    <td className="py-2 pr-3 whitespace-nowrap">{formatDateTime(m.created_at)}</td>
                    <td className="py-2 pr-3 whitespace-nowrap">
                      <div>{KIND_LABEL[m.kind]}</div>
                      <div className="text-xs text-ink-soft">{m.doc_code}</div>
                    </td>
                    <td className="py-2 pr-3">{m.product_name}</td>
                    <td className={cn('py-2 pr-3 text-right tabular-nums font-semibold whitespace-nowrap', m.qty < 0 ? 'text-danger' : 'text-success')}>
                      {m.qty > 0 ? '+' : ''}{formatQty(m.qty, m.unit)}
                    </td>
                    {productId && <td className="py-2 pr-3 text-right tabular-nums">{m.balance != null ? formatQty(m.balance) : '—'}</td>}
                    <td className="py-2 pr-3">{m.employee_name || '—'}</td>
                    <td className="py-2 pr-3 text-ink-soft">{m.created_by_name || '—'}</td>
                    <td className="py-2 text-right tabular-nums">{formatMoney(m.value, m.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------------------
interface EmpRow {
  employee_id: string; employee_name: string; position?: string | null; issue_docs: number;
  totals: CurrencyAmount[];
  products: { product_id: string; product_name: string; unit: string; issued: number; returned: number; net: number; currency: string; value: number }[];
}

function Employees({ period }: { period: P }) {
  const [open, setOpen] = useState<string | null>(null);
  const { data = [], isLoading } = useQuery<EmpRow[]>({
    queryKey: ['ombor', 'by-employee', period],
    queryFn: () => api.get('/ombor/reports/by-employee', { params: period }).then((r) => r.data),
  });
  if (isLoading) return <Skeleton />;
  if (data.length === 0) return <Card><EmptyState title="Bu davrda chiqim yo'q" /></Card>;
  return (
    <div className="space-y-2">
      <p className="text-xs text-ink-soft">Har bir xodimga berilgan detallar (qaytarilgani ayirilgan). Ustiga bosing — tafsilot.</p>
      {data.map((e) => (
        <div key={e.employee_id} className="card !p-0 overflow-hidden">
          <button type="button" onClick={() => setOpen(open === e.employee_id ? null : e.employee_id)}
                  className="w-full flex items-center justify-between gap-3 p-3 sm:p-4 text-left hover:bg-black/[0.02]">
            <div className="min-w-0">
              <div className="font-semibold truncate">{e.employee_name}</div>
              <div className="text-xs text-ink-soft">{e.position || '—'} · {e.issue_docs} ta chiqim · {e.products.length} xil detal</div>
            </div>
            <div className="text-right font-bold whitespace-nowrap">{fmtTotals(e.totals)}</div>
          </button>
          {open === e.employee_id && (
            <div className="border-t border-black/5 divide-y divide-black/5">
              {e.products.map((p) => (
                <div key={p.product_id} className="px-3 sm:px-4 py-2 flex flex-wrap items-center justify-between gap-x-4 text-sm">
                  <span className="font-medium">{p.product_name}</span>
                  <span className="text-xs text-ink-soft">
                    berildi {formatQty(p.issued, p.unit)}{p.returned ? ` · qaytdi ${formatQty(p.returned)}` : ''} ·{' '}
                    <b className="text-ink">sof {formatQty(p.net, p.unit)}</b> · {formatMoney(p.value, p.currency)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
interface NormRow { product_id: string; product_name: string; unit: string; expected: number; issued: number; diff: number; diff_pct?: number | null; currency: string; diff_value: number }
interface NormReport {
  produced: number; matched: number; rows: NormRow[];
  unmatched_production: { model?: string | null; kvm?: number | null; count: number }[];
  unlinked_materials: { material_id: string; material_name: string; expected_qty: number; unit?: string | null }[];
  issued_unplanned: NormRow[];
}
interface NormLink { material_id: string; material_name: string; material_unit?: string | null; used_in_recipes: number; product_id?: string | null; product_name?: string | null; product_unit?: string | null; factor: number }

function Norm({ period, products }: { period: P; products: StockRow[] }) {
  const { can } = usePermissions();
  const [links, setLinks] = useState(false);
  const { data, isLoading } = useQuery<NormReport>({
    queryKey: ['ombor', 'norm', period],
    queryFn: () => api.get('/ombor/reports/norm', { params: period }).then((r) => r.data),
  });
  if (isLoading || !data) return <Skeleton />;
  return (
    <div className="space-y-3">
      <Card>
        <p className="text-sm">
          Davrda <b>{data.produced}</b> ta kotyol ishlab chiqarilgan, shundan <b>{data.matched}</b> tasining tannarx tarkibi bor.
          Tarkib bo'yicha qancha detal ketishi kerak edi va «Ishlab chiqarish» maqsadida aslida qancha berildi:
        </p>
        {data.rows.length === 0 ? (
          <EmptyState title="Solishtirish uchun ma'lumot yo'q" description="Tannarx materiallarini ombor mahsulotlariga bog'lang (pastda)" />
        ) : (
          <div className="mt-3 space-y-2">
            {data.rows.map((r) => <NormLine key={r.product_id} r={r} />)}
          </div>
        )}
        {data.issued_unplanned.length > 0 && (
          <div className="mt-4">
            <div className="text-sm font-semibold mb-2">Tarkibda yo'q, lekin ishlab chiqarishga berilgan</div>
            <div className="space-y-2">{data.issued_unplanned.map((r) => <NormLine key={r.product_id} r={r} />)}</div>
          </div>
        )}
      </Card>
      {(data.unmatched_production.length > 0 || data.unlinked_materials.length > 0) && (
        <Card title="Hisobga olinmaganlar">
          {data.unmatched_production.length > 0 && (
            <div className="text-sm mb-2">
              Tannarx tarkibi topilmagan kotyollar:{' '}
              {data.unmatched_production.map((u) => `${u.model ?? '?'} ${u.kvm ?? ''} × ${u.count}`).join(', ')}
            </div>
          )}
          {data.unlinked_materials.length > 0 && (
            <div className="text-sm">
              Ombor mahsulotiga bog'lanmagan materiallar:{' '}
              {data.unlinked_materials.map((m) => `${m.material_name} (${formatQty(m.expected_qty, m.unit)})`).join(', ')}
            </div>
          )}
        </Card>
      )}
      {can('ombor:approve') && (
        <Card title="Material ↔ ombor mahsuloti" action={(
          <button className="btn-action border border-black/10" onClick={() => setLinks(!links)}>
            <Link2 size={14} /> {links ? 'Yopish' : 'Sozlash'}
          </button>
        )}>
          {links ? <NormLinks products={products} /> : (
            <p className="text-sm text-ink-soft">Tannarx tarkibidagi har bir material qaysi ombor mahsulotiga to'g'ri kelishini belgilang.</p>
          )}
        </Card>
      )}
    </div>
  );
}

function NormLine({ r }: { r: NormRow }) {
  const max = Math.max(r.expected, r.issued, 1);
  const over = r.diff > 0;
  return (
    <div className="rounded-button border border-black/10 p-3 text-sm">
      <div className="flex justify-between gap-2">
        <span className="font-medium">{r.product_name}</span>
        <span className={cn('font-semibold whitespace-nowrap', over ? 'text-danger' : r.diff < 0 ? 'text-warning' : 'text-success')}>
          {r.diff > 0 ? '+' : ''}{formatQty(r.diff, r.unit)}{r.diff_pct != null ? ` (${r.diff_pct > 0 ? '+' : ''}${r.diff_pct}%)` : ''}
        </span>
      </div>
      <div className="mt-2 space-y-1">
        <Bar label="Norma" value={r.expected} max={max} unit={r.unit} cls="bg-primary/60" />
        <Bar label="Berildi" value={r.issued} max={max} unit={r.unit} cls={over ? 'bg-danger' : 'bg-success'} />
      </div>
      {r.diff_value !== 0 && <div className="text-xs text-ink-soft mt-1">Farq qiymati: {formatMoney(r.diff_value, r.currency)}</div>}
    </div>
  );
}

function Bar({ label, value, max, unit, cls }: { label: string; value: number; max: number; unit: string; cls: string }) {
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-14 text-ink-soft shrink-0">{label}</span>
      <div className="flex-1 h-2 rounded-full bg-black/5 overflow-hidden">
        <div className={cn('h-full rounded-full', cls)} style={{ width: `${(value / max) * 100}%` }} />
      </div>
      <span className="w-20 text-right tabular-nums shrink-0">{formatQty(value, unit)}</span>
    </div>
  );
}

function NormLinks({ products }: { products: StockRow[] }) {
  const qc = useQueryClient();
  const { data = [], isLoading } = useQuery<NormLink[]>({
    queryKey: ['ombor', 'norm-links'],
    queryFn: () => api.get('/ombor/norm-links').then((r) => r.data),
  });
  const [factors, setFactors] = useState<Record<string, string>>({});
  const opts = useMemo(() => products.map((p) => ({ value: p.product_id, label: `${p.name} (${p.unit})` })), [products]);

  async function save(m: NormLink, productId: string | null, factorRaw?: string) {
    const factor = Number((factorRaw ?? factors[m.material_id] ?? String(m.factor)).replace(',', '.'));
    if (!factor || factor <= 0) return toast.error("Koeffitsient noto'g'ri");
    try {
      await api.put(`/ombor/norm-links/${m.material_id}`, { product_id: productId, factor });
      qc.invalidateQueries({ queryKey: ['ombor', 'norm-links'] });
      qc.invalidateQueries({ queryKey: ['ombor', 'norm'] });
      toast.success('Saqlandi');
    } catch (e) {
      toast.error(errMsg(e));
    }
  }

  if (isLoading) return <Skeleton rows={3} />;
  return (
    <div className="space-y-2">
      <p className="text-xs text-ink-soft">
        Koeffitsient — tarkib birligini ombor birligiga o'giradi (masalan tarkibda 1 m², omborda «list» → 1 m² = 0.33 list).
      </p>
      {data.map((m) => (
        <div key={m.material_id} className="rounded-button border border-black/10 p-3 grid grid-cols-1 sm:grid-cols-[1fr_1.4fr_110px] gap-2 items-center">
          <div className="text-sm">
            <div className="font-medium">{m.material_name}</div>
            <div className="text-xs text-ink-soft">{m.material_unit || '—'} · {m.used_in_recipes} ta tarkibda</div>
          </div>
          <Select value={m.product_id ?? ''} onChange={(v) => save(m, v || null)} allowEmpty emptyLabel="— bog'lanmagan —" placeholder="— bog'lanmagan —"
                  searchable options={opts} />
          <input className="input text-center" inputMode="decimal" title="Koeffitsient"
                 value={factors[m.material_id] ?? String(m.factor)}
                 onChange={(e) => setFactors({ ...factors, [m.material_id]: e.target.value })}
                 onBlur={(e) => m.product_id && e.target.value !== String(m.factor) && save(m, m.product_id ?? null, e.target.value)} />
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
interface ShortageRep {
  rows: { count_id: string; count_code: string; count_date: string; responsible_name?: string | null; product_id: string; product_name: string; unit: string; system_qty: number; counted_qty: number; diff: number; currency: string; value: number }[];
  by_person: { responsible_name: string; totals: CurrencyAmount[]; surplus: CurrencyAmount[] }[];
}

function Shortage({ period, onOpenDoc }: { period: P; onOpenDoc: (t: 'count', id: string) => void }) {
  const { data, isLoading } = useQuery<ShortageRep>({
    queryKey: ['ombor', 'shortage', period],
    queryFn: () => api.get('/ombor/reports/shortage', { params: period }).then((r) => r.data),
  });
  if (isLoading || !data) return <Skeleton />;
  if (data.rows.length === 0) return <Card><EmptyState title="Kamomad yo'q" description="Bu davrda tasdiqlangan inventarizatsiyada farq chiqmagan" /></Card>;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
        {data.by_person.map((p) => (
          <div key={p.responsible_name} className="card !p-3">
            <div className="text-sm font-semibold">{p.responsible_name}</div>
            <div className="text-danger font-bold">{fmtTotals(p.totals)}</div>
            {p.surplus.length > 0 && <div className="text-xs text-ink-soft">Ortiqcha: {fmtTotals(p.surplus)}</div>}
          </div>
        ))}
      </div>
      <Card>
        <div className="space-y-2">
          {data.rows.map((r, i) => (
            <button key={i} type="button" onClick={() => onOpenDoc('count', r.count_id)}
                    className="w-full text-left rounded-button border border-black/10 p-3 text-sm hover:bg-black/[0.02]">
              <div className="flex justify-between gap-2">
                <span className="font-medium">{r.product_name}</span>
                <span className={cn('font-bold whitespace-nowrap', r.diff < 0 ? 'text-danger' : 'text-warning')}>
                  {r.diff > 0 ? '+' : ''}{formatQty(r.diff, r.unit)} · {formatMoney(Math.abs(r.value), r.currency)}
                </span>
              </div>
              <div className="text-xs text-ink-soft mt-1">
                {r.count_code} · {formatDate(r.count_date)} · tizimda {formatQty(r.system_qty)}, sanaldi {formatQty(r.counted_qty)}
                {r.responsible_name ? ` · ${r.responsible_name}` : ''}
              </div>
            </button>
          ))}
        </div>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------------------
interface ReconRep {
  rows: { product_id: string; product_name: string; supplier_name?: string | null; unit: string; purchased: number; received: number; pending: number; missing: number; extra: number; currency: string; missing_value: number }[];
  pending_old: PendingLoad[];
}

function Reconcile({ period }: { period: P }) {
  const [onlyIssues, setOnlyIssues] = useState(true);
  const { data, isLoading } = useQuery<ReconRep>({
    queryKey: ['ombor', 'reconcile', period],
    queryFn: () => api.get('/ombor/reports/reconcile', { params: period }).then((r) => r.data),
  });
  if (isLoading || !data) return <Skeleton />;
  const rows = onlyIssues ? data.rows.filter((r) => r.missing !== 0 || r.pending > 0 || r.extra > 0) : data.rows;
  return (
    <div className="space-y-3">
      {data.pending_old.length > 0 && (
        <div className="rounded-button bg-danger/10 text-danger px-3 py-2 text-sm">
          <b>{data.pending_old.length} ta yuk</b> 2 kundan ortiq omborchi tasdiqlashini kutmoqda:{' '}
          {data.pending_old.map((p) => `${p.supplier_name} (${formatDate(p.created_at)})`).join(', ')}
        </div>
      )}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <p className="text-xs text-ink-soft">Ta'minot «olib keldim» degan miqdor bilan omborchi sanagan miqdor.</p>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={onlyIssues} onChange={(e) => setOnlyIssues(e.target.checked)} />
            Faqat farqlilar
          </label>
        </div>
        {rows.length === 0 ? <EmptyState title="Farq yo'q" description="Hamma xarid to'liq qabul qilingan" /> : (
          <div className="space-y-2">
            {rows.map((r) => (
              <div key={r.product_id} className={cn('rounded-button border p-3 text-sm',
                r.missing > 0 ? 'border-danger/40 bg-danger/5' : 'border-black/10')}>
                <div className="flex justify-between gap-2">
                  <div>
                    <div className="font-medium">{r.product_name}</div>
                    <div className="text-xs text-ink-soft">{r.supplier_name}</div>
                  </div>
                  {r.missing > 0 && (
                    <div className="text-right text-danger font-bold whitespace-nowrap">
                      −{formatQty(r.missing, r.unit)}
                      <div className="text-xs font-medium">{formatMoney(r.missing_value, r.currency)}</div>
                    </div>
                  )}
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-1 mt-2 text-xs">
                  <span>Xarid: <b>{formatQty(r.purchased)}</b></span>
                  <span>Qabul: <b>{formatQty(r.received)}</b></span>
                  <span className={r.pending ? 'text-warning' : ''}>Kutilmoqda: <b>{formatQty(r.pending)}</b></span>
                  <span>Xaridsiz: <b>{formatQty(r.extra)}</b></span>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
