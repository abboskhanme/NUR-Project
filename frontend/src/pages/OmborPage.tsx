import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import {
  AlertTriangle, ClipboardList, FileSpreadsheet, PackageCheck, PackageMinus, PackagePlus,
  Paperclip, Plus, Search, Truck, Warehouse,
} from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { downloadFile } from '@/lib/download';
import { formatDate, formatDateTime, formatMoney, formatQty } from '@/lib/format';
import { usePermissions } from '@/lib/permissions';
import Card from '@/components/ui/Card';
import EmptyState from '@/components/ui/EmptyState';
import Select from '@/components/ui/Select';
import ReceiptModal from '@/features/ombor/ReceiptModal';
import IssueModal from '@/features/ombor/IssueModal';
import DocDetailModal from '@/features/ombor/DocDetailModal';
import CountModal, { CountCreateModal } from '@/features/ombor/CountModal';
import ReportsTab from '@/features/ombor/ReportsTab';
import DayTab from '@/features/ombor/DayTab';
import { NewProductSheet, ProductThumb } from '@/features/ombor/media';
import { ProductCardModal } from '@/features/ombor/TurnoverTab';
import TurnoverTab from '@/features/ombor/TurnoverTab';
import { DayGroupedDocs } from '@/features/ombor/DocCards';
import { MonthPicker, Pills, Skeleton, Stat, StatusBadge } from '@/features/ombor/ui';
import {
  PURPOSE_LABEL, SOURCE_LABEL, fmtTotals, monthRange, sumTotals,
  type Doc, type TurnoverReport, type DocType, type LookupItem, type OmborSummary, type PendingLoad, type StockRow,
} from '@/features/ombor/types';

type Tab = 'day' | 'stock' | 'receipts' | 'issues' | 'turnover' | 'counts' | 'reports';
const TABS: Tab[] = ['day', 'stock', 'receipts', 'issues', 'turnover', 'counts', 'reports'];

/**
 * Kirim-chiqim (ombor nazorati). Every part that enters or leaves is a signed
 * document; confirmed documents can only be reversed by storno. See docs/SPEC.md.
 * Mobile-first: cards on phones, tables from md up, full-screen forms.
 */
export default function OmborPage() {
  const qc = useQueryClient();
  const { can } = usePermissions();
  const canWrite = can('ombor:write');
  const [params, setParams] = useSearchParams();
  const tab = (TABS.includes(params.get('tab') as Tab) ? params.get('tab') : 'day') as Tab;
  const setTab = (t: Tab) => setParams((p) => { p.set('tab', t); return p; }, { replace: true });

  const [receiving, setReceiving] = useState<PendingLoad | null | 'manual'>(null);
  const [issuing, setIssuing] = useState(false);
  const [creatingCount, setCreatingCount] = useState(false);
  const [countId, setCountId] = useState<string | null>(null);
  const [detail, setDetail] = useState<{ type: DocType; id: string } | null>(null);

  const { data: summary } = useQuery<OmborSummary>({
    queryKey: ['ombor', 'summary'],
    queryFn: () => api.get('/ombor/summary').then((r) => r.data),
  });
  const { data: products = [], isLoading: loadingStock } = useQuery<StockRow[]>({
    queryKey: ['ombor', 'stock'],
    queryFn: () => api.get('/ombor/stock').then((r) => r.data),
  });
  const { data: pending = [] } = useQuery<PendingLoad[]>({
    queryKey: ['ombor', 'pending'],
    queryFn: () => api.get('/ombor/pending').then((r) => r.data),
  });

  const refresh = () => qc.invalidateQueries({ queryKey: ['ombor'] });
  const openDoc = (type: DocType, id: string) => (type === 'count' ? openCount(id) : setDetail({ type, id }));
  const openCount = (id: string) => setCountId(id);
  const openDocObj = (d: Doc) => openDoc(d.doc_type, d.id);

  return (
    <div className="space-y-4 pb-20 md:pb-0">
      <div className="flex items-start justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold">Kirim-chiqim</h1>
          <p className="text-sm text-ink-soft">Har bir detal — kim olib keldi, kim sanadi, kimga berildi</p>
        </div>
        {canWrite && (
          <div className="hidden md:flex gap-2">
            <button className="btn-ghost border border-black/10" onClick={() => setReceiving('manual')}>
              <PackagePlus size={16} /> Kirim
            </button>
            <button className="btn-primary" onClick={() => setIssuing(true)}>
              <PackageMinus size={16} /> Chiqim
            </button>
          </div>
        )}
      </div>

      {summary && !summary.live && (
        <div className="rounded-button bg-warning/10 text-warning px-3 py-2 text-sm">
          Modul hali ishga tushmagan — migratsiyani bajaring.
        </div>
      )}

      {/* Pending loads banner — the most important action for the omborchi */}
      {pending.length > 0 && (
        <button type="button" onClick={() => setTab('receipts')}
                className={cn('w-full text-left rounded-card px-4 py-3 flex items-center gap-3 border',
                  summary?.pending_old ? 'bg-danger/10 border-danger/30 text-danger' : 'bg-primary/10 border-primary/20 text-primary')}>
          <Truck size={22} className="shrink-0" />
          <div className="flex-1">
            <div className="font-semibold">{pending.length} ta yuk qabul qilinishini kutmoqda</div>
            <div className="text-xs opacity-80">
              {summary?.pending_old ? `${summary.pending_old} tasi 2 kundan beri turibdi · ` : ''}Sanab, tasdiqlang
            </div>
          </div>
        </button>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-2 sm:gap-3">
        <Stat icon={<Warehouse size={18} />} label="Mahsulotlar" value={String(summary?.products ?? '—')}
              sub={summary ? fmtTotals(summary.stock_value) : undefined} onClick={() => setTab('stock')} />
        <Stat icon={<AlertTriangle size={18} />} label="Kam / tugagan" accent="text-warning"
              value={summary ? `${summary.low} / ${summary.out}` : '—'} onClick={() => setTab('stock')} />
        <Stat icon={<PackagePlus size={18} />} label="Bugun kirim" value={String(summary?.receipts_today ?? '—')}
              onClick={() => setTab('receipts')} />
        <Stat icon={<PackageMinus size={18} />} label="Bugun chiqim" value={String(summary?.issues_today ?? '—')}
              onClick={() => setTab('issues')} />
        <div className="col-span-2 lg:col-span-1">
          <Stat icon={<ClipboardList size={18} />} label="Ochiq sanoq" value={String(summary?.draft_counts ?? '—')}
                onClick={() => setTab('counts')} />
        </div>
      </div>

      <Pills value={tab} onChange={setTab} items={[
        { key: 'day', label: 'Kunlik' },
        { key: 'stock', label: 'Mahsulotlar' },
        { key: 'receipts', label: 'Kirim', badge: pending.length },
        { key: 'issues', label: 'Chiqim' },
        { key: 'turnover', label: 'Aylanma' },
        { key: 'counts', label: 'Inventarizatsiya', badge: summary?.draft_counts },
        { key: 'reports', label: 'Hisobotlar' },
      ]} />

      {tab === 'day' && <DayTab onOpen={openDocObj} onOpenDoc={openDoc} />}
      {tab === 'stock' && <StockTab products={products} loading={loadingStock} onOpenDoc={openDoc} />}
      {tab === 'receipts' && (
        <ReceiptsTab pending={pending} onReceive={(l) => setReceiving(l)} onOpen={openDocObj}
                     onNew={() => setReceiving('manual')} canWrite={canWrite} />
      )}
      {tab === 'issues' && <IssuesTab onOpen={openDocObj} onNew={() => setIssuing(true)} canWrite={canWrite} />}
      {tab === 'turnover' && <TurnoverTab onOpenDoc={openDoc} />}
      {tab === 'counts' && <CountsTab onOpen={openDocObj} onNew={() => setCreatingCount(true)} canWrite={canWrite} />}
      {tab === 'reports' && <ReportsTab products={products} onOpenDoc={openDoc} />}

      {/* Phone/tablet: thumb-reach action bar */}
      {canWrite && (
        <div className="md:hidden fixed left-0 right-0 z-30 px-3 pb-2"
             style={{ bottom: 'calc(4rem + env(safe-area-inset-bottom))' }}>
          <div className="grid grid-cols-2 gap-2 bg-card/95 backdrop-blur rounded-card shadow-cozy border border-black/5 p-2">
            <button className="btn-ghost border border-black/10 !py-3"
                    onClick={() => (pending.length === 1 ? setReceiving(pending[0])
                      : pending.length > 1 ? setTab('receipts') : setReceiving('manual'))}>
              <PackagePlus size={18} /> Kirim
            </button>
            <button className="btn-primary !py-3" onClick={() => setIssuing(true)}>
              <PackageMinus size={18} /> Chiqim
            </button>
          </div>
        </div>
      )}

      {receiving && (
        <ReceiptModal load={receiving === 'manual' ? null : receiving} products={products}
                      onClose={() => setReceiving(null)} onSaved={refresh} />
      )}
      {issuing && <IssueModal products={products} onClose={() => setIssuing(false)} onSaved={refresh} />}
      {creatingCount && (
        <CountCreateModal onClose={() => setCreatingCount(false)}
                          onCreated={(d) => { setCreatingCount(false); refresh(); setCountId(d.id); }} />
      )}
      {countId && <CountModal id={countId} onClose={() => { setCountId(null); refresh(); }} />}
      {detail && <DocDetailModal docType={detail.type} id={detail.id} onClose={() => setDetail(null)} />}
    </div>
  );
}

// ---------------------------------------------------------------------------
/** Opens a product's kartochka for the current month (loads its turnover row first). */
function ProductCard({ p, onClose, onOpenDoc }: {
  p: StockRow; onClose: () => void; onOpenDoc: (type: DocType, id: string) => void;
}) {
  const now = new Date();
  const [from, to] = monthRange(now.getFullYear(), now.getMonth() + 1);
  const { data } = useQuery<TurnoverReport>({
    queryKey: ['ombor', 'turnover', { date_from: from, date_to: to, supplier_id: p.supplier_id, all: true }],
    queryFn: () => api.get('/ombor/reports/turnover', {
      params: { date_from: from, date_to: to, supplier_id: p.supplier_id, include_zero: true },
    }).then((r) => r.data),
  });
  const row = data?.rows.find((r) => r.product_id === p.product_id);
  if (!row) return null;
  return <ProductCardModal row={row} from={from} to={to} onClose={onClose}
                           onOpenDoc={(t, id) => { onClose(); onOpenDoc(t, id); }} />;
}

function StockTab({ products, loading, onOpenDoc }: {
  products: StockRow[]; loading: boolean; onOpenDoc: (type: DocType, id: string) => void;
}) {
  const { can } = usePermissions();
  const qc = useQueryClient();
  const [card, setCard] = useState<StockRow | null>(null);
  const [creating, setCreating] = useState(false);
  const { data: suppliers = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'suppliers'],
    queryFn: () => api.get('/ombor/lookups/suppliers').then((r) => r.data),
    enabled: creating,
  });
  const onPhoto = can('ombor:write') ? () => qc.invalidateQueries({ queryKey: ['ombor', 'stock'] }) : undefined;
  const [search, setSearch] = useState('');
  const [scope, setScope] = useState('');
  const [status, setStatus] = useState('');
  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    const rank = { out: 0, low: 1, ok: 2, none: 3 } as const;
    return products
      .filter((p) => (!q || p.name.toLowerCase().includes(q) || (p.supplier_name ?? '').toLowerCase().includes(q))
        && (!scope || p.scope === scope) && (!status || p.status === status))
      .sort((a, b) => rank[a.status] - rank[b.status] || a.name.localeCompare(b.name));
  }, [products, search, scope, status]);

  return (
    <Card title={`Tovar va zapchastlar ro'yxati (${products.length})`} action={can('ombor:write') ? (
      <button className="btn-primary !py-1.5" onClick={() => setCreating(true)}><Plus size={16} /> Yangi mahsulot</button>
    ) : undefined}>
      <p className="text-xs text-ink-soft -mt-2 mb-3">
        Barcha tovar va zapchastlar shu yerda: rasmi, qoldig'i, qiymati. Yangi mahsulot shu tugma orqali yoki
        kirim paytida «Ro'yxatda yo'q — yangi mahsulot» orqali qo'shiladi. Rasm qo'yish uchun kichik rasmni bosing,
        hamma kirim-chiqimini ko'rish uchun qatorni bosing.
      </p>
      <div className="flex flex-wrap gap-2 mb-3">
        <div className="flex items-center gap-2 flex-1 min-w-[200px] bg-white border border-black/10 rounded-button px-3 py-2">
          <Search size={16} className="text-ink/40" />
          <input placeholder="Mahsulot yoki yetkazib beruvchi..." value={search} onChange={(e) => setSearch(e.target.value)}
                 className="bg-transparent outline-none flex-1 text-sm min-w-0" />
        </div>
        <div className="grid grid-cols-2 gap-2 w-full sm:w-auto">
          <Select value={scope} onChange={setScope} allowEmpty emptyLabel="Ichki + tashqi" placeholder="Ichki + tashqi"
                  options={[{ value: 'ichki', label: 'Ichki' }, { value: 'tashqi', label: 'Tashqi' }]} />
          <Select value={status} onChange={setStatus} allowEmpty emptyLabel="Barcha holat" placeholder="Barcha holat"
                  options={[{ value: 'low', label: 'Kam qoldi' }, { value: 'out', label: 'Tugagan' }, { value: 'ok', label: 'Yetarli' }]} />
        </div>
        {can('ombor:export') && (
          <button className="btn-ghost border border-black/10"
                  onClick={() => downloadFile('/ombor/stock/export.xlsx', 'ombor-qoldiq.xlsx', { scope: scope || undefined }).catch(() => toast.error('Xatolik'))}>
            <FileSpreadsheet size={16} /> Excel
          </button>
        )}
      </div>
      {loading ? <Skeleton /> : rows.length === 0 ? <EmptyState title="Mahsulot topilmadi" /> : (
        <>
          <div className="md:hidden divide-y divide-black/5">
            {rows.map((p) => (
              <div key={p.product_id} onClick={() => setCard(p)}
                   className="py-2.5 flex items-center justify-between gap-3 cursor-pointer active:bg-black/5">
                <ProductThumb id={p.product_id} v={p.photo_v} size={48} onUploaded={onPhoto} />
                <div className="min-w-0 flex-1">
                  <div className="font-medium truncate">{p.name}</div>
                  <div className="text-xs text-ink-soft truncate">{p.supplier_name} · {p.scope}</div>
                </div>
                <div className="text-right shrink-0">
                  <div className={cn('font-bold tabular-nums', p.status === 'out' ? 'text-danger' : p.status === 'low' ? 'text-warning' : '')}>
                    {formatQty(p.qty, p.unit)}
                  </div>
                  {p.status !== 'ok' && <StatusBadge status={p.status} />}
                </div>
              </div>
            ))}
          </div>
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-ink-soft border-b border-black/5">
                <tr>
                  <th className="py-2 pr-3">Mahsulot</th><th className="py-2 pr-3">Yetkazib beruvchi</th>
                  <th className="py-2 pr-3 text-right">Qoldiq</th><th className="py-2 pr-3 text-right">Min.</th>
                  <th className="py-2 pr-3 text-right">Qiymat</th><th className="py-2 pr-3">Holat</th>
                  <th className="py-2">Oxirgi harakat</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((p) => (
                  <tr key={p.product_id} onClick={() => setCard(p)} className="border-b border-black/5 hover:bg-black/5 cursor-pointer">
                    <td className="py-2 pr-3 font-medium">
                      <div className="flex items-center gap-3">
                        <ProductThumb id={p.product_id} v={p.photo_v} size={40} onUploaded={onPhoto} />
                        <span>{p.name}{p.archived && <span className="text-xs text-ink-soft"> (arxiv)</span>}</span>
                      </div>
                    </td>
                    <td className="py-2 pr-3 text-ink-soft">{p.supplier_name} · {p.scope}</td>
                    <td className="py-2 pr-3 text-right tabular-nums font-semibold">{formatQty(p.qty, p.unit)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums text-ink-soft">{p.min_qty ? formatQty(p.min_qty) : '—'}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(p.value, p.currency)}</td>
                    <td className="py-2 pr-3"><StatusBadge status={p.status} /></td>
                    <td className="py-2 text-ink-soft whitespace-nowrap">{p.last_move_at ? formatDateTime(p.last_move_at) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {card && <ProductCard p={card} onClose={() => setCard(null)} onOpenDoc={onOpenDoc} />}
      {creating && (
        <NewProductSheet suppliers={suppliers} onClose={() => setCreating(false)}
                         onCreated={() => { setCreating(false); qc.invalidateQueries({ queryKey: ['ombor'] }); }} />
      )}
    </Card>
  );
}

// ---------------------------------------------------------------------------
function useMonth() {
  const now = new Date();
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [year, setYear] = useState(now.getFullYear());
  const [from, to] = monthRange(year, month);
  return { month, year, from, to, set: (m: number, y: number) => { setMonth(m); setYear(y); } };
}

function ReceiptsTab({ pending, onReceive, onOpen, onNew, canWrite }: {
  pending: PendingLoad[]; onReceive: (l: PendingLoad) => void; onOpen: (d: Doc) => void;
  onNew: () => void; canWrite: boolean;
}) {
  const m = useMonth();
  const [source, setSource] = useState('');
  const params = { date_from: m.from, date_to: m.to, source: source || undefined };
  const { data = [], isLoading } = useQuery<Doc[]>({
    queryKey: ['ombor', 'receipts', params],
    queryFn: () => api.get('/ombor/receipts', { params }).then((r) => r.data),
  });
  const live = data.filter((d) => d.status === 'confirmed');
  return (
    <div className="space-y-3">
      <Card title={<span className="flex items-center gap-2"><Truck size={18} className="text-primary" /> Kutilayotgan yuklar ({pending.length})</span>}>
        {pending.length === 0 ? (
          <p className="text-sm text-ink-soft">Hamma yuk qabul qilingan. Ta'minot yangi xarid kiritsa — shu yerda paydo bo'ladi.</p>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-2">
            {pending.map((l) => (
              <div key={l.key} className="rounded-button border border-primary/30 bg-primary/[0.03] p-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold truncate">{l.supplier_name}</div>
                    <div className="text-xs text-ink-soft">{formatDateTime(l.created_at)} · {l.created_by_name || '—'} · {l.scope}</div>
                  </div>
                  {canWrite && (
                    <button className="btn-primary !px-3 !py-2 shrink-0" onClick={() => onReceive(l)}>
                      <PackageCheck size={16} /> Qabul
                    </button>
                  )}
                </div>
                <div className="text-sm mt-2 text-ink-soft">
                  {l.lines.map((x) => `${x.product_name} — ${formatQty(x.qty, x.unit)}`).join(' · ')}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
      <Card title="Kirim hujjatlari — kunlar bo'yicha" action={canWrite ? (
        <button className="btn-ghost border border-black/10 !py-1.5" onClick={onNew}><PackagePlus size={16} /> Boshqa kirim</button>
      ) : undefined}>
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <MonthPicker month={m.month} year={m.year} onChange={m.set} />
          <div className="w-full sm:w-48">
            <Select value={source} onChange={setSource} allowEmpty emptyLabel="Barcha turlar" placeholder="Barcha turlar"
                    options={Object.entries(SOURCE_LABEL).map(([v, l]) => ({ value: v, label: l }))} />
          </div>
          <div className="text-sm text-ink-soft sm:ml-auto">
            {live.length} ta kirim · <b className="text-ink">{fmtTotals(sumTotals(live.map((d) => d.totals)))}</b>
          </div>
        </div>
        <DayGroupedDocs docs={data} loading={isLoading} onOpen={onOpen} empty="Bu oyda kirim yo'q" />
      </Card>
    </div>
  );
}

function IssuesTab({ onOpen, onNew, canWrite }: { onOpen: (d: Doc) => void; onNew: () => void; canWrite: boolean }) {
  const m = useMonth();
  const [employeeId, setEmployeeId] = useState('');
  const [purpose, setPurpose] = useState('');
  const params = { date_from: m.from, date_to: m.to, employee_id: employeeId || undefined, purpose: purpose || undefined };
  const { data = [], isLoading } = useQuery<Doc[]>({
    queryKey: ['ombor', 'issues', params],
    queryFn: () => api.get('/ombor/issues', { params }).then((r) => r.data),
  });
  const { data: employees = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'employees'],
    queryFn: () => api.get('/ombor/lookups/employees').then((r) => r.data),
  });
  const live = data.filter((d) => d.status === 'confirmed');
  return (
    <Card title="Chiqim hujjatlari — kunlar bo'yicha" action={canWrite ? (
      <button className="btn-primary !py-1.5 hidden md:inline-flex" onClick={onNew}><PackageMinus size={16} /> Yangi chiqim</button>
    ) : undefined}>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <MonthPicker month={m.month} year={m.year} onChange={m.set} />
        <div className="grid grid-cols-2 gap-2 w-full sm:w-auto sm:flex">
          <div className="sm:w-56">
            <Select value={employeeId} onChange={setEmployeeId} allowEmpty emptyLabel="Barcha xodimlar" placeholder="Barcha xodimlar" searchable
                    options={employees.map((e) => ({ value: e.id, label: e.label }))} />
          </div>
          <div className="sm:w-44">
            <Select value={purpose} onChange={setPurpose} allowEmpty emptyLabel="Barcha maqsad" placeholder="Barcha maqsad"
                    options={Object.entries(PURPOSE_LABEL).map(([v, l]) => ({ value: v, label: l }))} />
          </div>
        </div>
        <div className="text-sm text-ink-soft sm:ml-auto">
          {live.length} ta chiqim · <b className="text-ink">{fmtTotals(sumTotals(live.map((d) => d.totals)))}</b>
        </div>
      </div>
      <DayGroupedDocs docs={data} loading={isLoading} onOpen={onOpen} empty="Bu oyda chiqim yo'q" />
    </Card>
  );
}

function CountsTab({ onOpen, onNew, canWrite }: { onOpen: (d: Doc) => void; onNew: () => void; canWrite: boolean }) {
  const { data = [], isLoading } = useQuery<Doc[]>({
    queryKey: ['ombor', 'counts'],
    queryFn: () => api.get('/ombor/counts').then((r) => r.data),
  });
  return (
    <Card title="Inventarizatsiya" action={canWrite ? (
      <button className="btn-primary !py-1.5" onClick={onNew}><ClipboardList size={16} /> Yangi sanoq</button>
    ) : undefined}>
      <p className="text-xs text-ink-soft mb-3">
        Omborni jismonan sanab, tizim bilan solishtirish. Sanovchilarga tizimdagi son ko'rinmaydi — ular ko'rganini yozadi.
      </p>
      <DayGroupedDocs docs={data} loading={isLoading} onOpen={onOpen} empty="Inventarizatsiya hali o'tkazilmagan" />
    </Card>
  );
}
