import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ArrowDownLeft, ArrowUpRight, ClipboardList } from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { formatQty } from '@/lib/format';
import Card from '@/components/ui/Card';
import { DocCard } from './DocCards';
import { DayPicker, Skeleton, Stat } from './ui';
import { ProductCardModal } from './TurnoverTab';
import {
  dayBadge, dayTitle, fmtTotals, isoDate, sumTotals,
  type Doc, type TurnoverReport, type TurnoverRow,
} from './types';

/**
 * Kunlik — one day at a time: what came in, what went out, to whom,
 * and how each product's qoldiq moved that day.
 */
export default function DayTab({ onOpen, onOpenDoc }: {
  onOpen: (d: Doc) => void;
  onOpenDoc: (type: 'receipt' | 'issue' | 'count', id: string) => void;
}) {
  const [day, setDay] = useState(isoDate(new Date()));
  const [card, setCard] = useState<TurnoverRow | null>(null);
  const p = { date_from: day, date_to: day };

  const receipts = useQuery<Doc[]>({
    queryKey: ['ombor', 'receipts', p],
    queryFn: () => api.get('/ombor/receipts', { params: p }).then((r) => r.data),
  });
  const issues = useQuery<Doc[]>({
    queryKey: ['ombor', 'issues', p],
    queryFn: () => api.get('/ombor/issues', { params: p }).then((r) => r.data),
  });
  const turnover = useQuery<TurnoverReport>({
    queryKey: ['ombor', 'turnover', p],
    queryFn: () => api.get('/ombor/reports/turnover', { params: p }).then((r) => r.data),
  });

  const rc = (receipts.data ?? []).filter((d) => d.status === 'confirmed');
  const is = (issues.data ?? []).filter((d) => d.status === 'confirmed');
  const diffs = rc.filter((d) => d.has_discrepancy).length;
  const moved = (turnover.data?.rows ?? []).filter((r) => r.receipt || r.issue || r.adjust);
  const badge = dayBadge(day);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <DayPicker value={day} onChange={setDay} />
        <div className="text-sm font-semibold">
          {dayTitle(day)} {badge && <span className="badge bg-primary/10 text-primary ml-1">{badge}</span>}
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 sm:gap-3">
        <Stat icon={<ArrowDownLeft size={18} />} label="Kirim" value={`${rc.length} ta`}
              sub={fmtTotals(sumTotals(rc.map((d) => d.totals)))} accent="text-success" />
        <Stat icon={<ArrowUpRight size={18} />} label="Chiqim" value={`${is.length} ta`}
              sub={fmtTotals(sumTotals(is.map((d) => d.totals)))} accent="text-danger" />
        <Stat icon={<AlertTriangle size={18} />} label="Farq bilan kelgan" value={`${diffs} ta`}
              accent={diffs ? 'text-warning' : undefined} />
        <Stat icon={<ClipboardList size={18} />} label="Harakatlangan mahsulot" value={`${moved.length} xil`} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <Card title={<span className="flex items-center gap-2 text-success"><ArrowDownLeft size={18} /> Kirim ({receipts.data?.length ?? 0})</span>}>
          {receipts.isLoading ? <Skeleton rows={2} /> : (receipts.data ?? []).length === 0 ? (
            <p className="text-sm text-ink-soft">Bu kuni kirim bo'lmagan</p>
          ) : (
            <div className="space-y-2">{receipts.data!.map((d) => <DocCard key={d.id} d={d} onOpen={onOpen} />)}</div>
          )}
        </Card>
        <Card title={<span className="flex items-center gap-2 text-danger"><ArrowUpRight size={18} /> Chiqim ({issues.data?.length ?? 0})</span>}>
          {issues.isLoading ? <Skeleton rows={2} /> : (issues.data ?? []).length === 0 ? (
            <p className="text-sm text-ink-soft">Bu kuni chiqim bo'lmagan</p>
          ) : (
            <div className="space-y-2">{issues.data!.map((d) => <DocCard key={d.id} d={d} onOpen={onOpen} />)}</div>
          )}
        </Card>
      </div>

      <Card title="Mahsulotlar bo'yicha — shu kun">
        {turnover.isLoading ? <Skeleton rows={3} /> : moved.length === 0 ? (
          <p className="text-sm text-ink-soft">Bu kuni hech bir mahsulot harakatlanmagan</p>
        ) : (
          <div className="divide-y divide-black/5">
            <div className="hidden sm:grid grid-cols-[1fr_repeat(4,90px)] gap-2 text-xs text-ink-soft pb-2 text-right">
              <span className="text-left">Mahsulot</span><span>Ertalab</span><span>Kirim</span><span>Chiqim</span><span>Kechqurun</span>
            </div>
            {moved.map((r) => (
              <button key={r.product_id} type="button" onClick={() => setCard(r)}
                      className="w-full text-left py-2 grid grid-cols-2 sm:grid-cols-[1fr_repeat(4,90px)] gap-x-2 gap-y-1 items-center hover:bg-black/[0.02] tabular-nums">
                <span className="col-span-2 sm:col-span-1 font-medium text-sm truncate">{r.name}</span>
                <span className="text-xs sm:text-sm sm:text-right text-ink-soft"><span className="sm:hidden">Ertalab: </span>{formatQty(r.opening)}</span>
                <span className="text-xs sm:text-sm text-right text-success font-medium">{r.receipt ? '+' + formatQty(r.receipt) : '—'}</span>
                <span className="text-xs sm:text-sm sm:text-right text-danger font-medium"><span className="sm:hidden text-ink-soft font-normal">Chiqim: </span>{r.issue ? '−' + formatQty(r.issue) : '—'}</span>
                <span className={cn('text-xs sm:text-sm text-right font-bold')}><span className="sm:hidden text-ink-soft font-normal">Kechqurun: </span>{formatQty(r.closing, r.unit)}</span>
              </button>
            ))}
          </div>
        )}
      </Card>

      {card && <ProductCardModal row={card} from={day} to={day} onClose={() => setCard(null)}
                                 onOpenDoc={(t, id) => { setCard(null); onOpenDoc(t, id); }} />}
    </div>
  );
}
