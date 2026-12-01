import { useMemo } from 'react';
import { Paperclip } from 'lucide-react';

import { cn } from '@/lib/cn';
import { formatDate } from '@/lib/format';
import EmptyState from '@/components/ui/EmptyState';
import { DayHeader, Skeleton } from './ui';
import {
  DOC_STATUS_META, PURPOSE_LABEL, SOURCE_LABEL, fmtTotals, sumTotals, type Doc,
} from './types';

const time = (iso: string) => {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
};

export function DocCard({ d, onOpen, showDate }: { d: Doc; onOpen: (d: Doc) => void; showDate?: boolean }) {
  const kind = d.doc_type;
  const who = kind === 'receipt'
    ? (d.supplier_name || d.employee_name || (d.source ? SOURCE_LABEL[d.source] : ''))
    : kind === 'issue' ? d.employee_name : (d.employee_name || "Mas'ul ko'rsatilmagan");
  const sub = kind === 'receipt' ? [d.source ? SOURCE_LABEL[d.source] : null, d.delivered_by].filter(Boolean).join(' · ')
    : kind === 'issue' ? [d.purpose ? PURPOSE_LABEL[d.purpose] : null, d.service_ticket_code, d.order_code].filter(Boolean).join(' · ')
    : `${d.line_count} ta mahsulot`;
  const tone = kind === 'receipt' ? 'border-l-success' : kind === 'issue' ? 'border-l-danger' : 'border-l-primary';
  return (
    <button type="button" onClick={() => onOpen(d)}
            className={cn('w-full text-left rounded-button border border-l-4 p-3 hover:bg-black/[0.02] active:bg-black/5', tone,
              d.status === 'cancelled' ? 'border-black/10 opacity-60' : d.has_discrepancy ? 'border-warning/50' : 'border-black/10')}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className={cn('font-semibold', d.status === 'cancelled' && 'line-through')}>{d.code}</span>
            {d.status !== 'confirmed' && <span className={cn('badge', DOC_STATUS_META[d.status].cls)}>{DOC_STATUS_META[d.status].label}</span>}
            {d.has_discrepancy && d.status !== 'cancelled' && <span className="badge bg-warning/15 text-warning">Farq</span>}
            {d.attachment_count > 0 && <Paperclip size={13} className="text-ink-soft" />}
          </div>
          <div className="text-sm truncate">{who}</div>
          <div className="text-xs text-ink-soft truncate">
            {d.line_count} ta mahsulot{sub ? ` · ${sub}` : ''}
          </div>
        </div>
        <div className="text-right shrink-0">
          <div className="text-sm font-semibold whitespace-nowrap">
            {kind === 'count' && d.shortage.length ? <span className="text-danger">−{fmtTotals(d.shortage)}</span> : fmtTotals(d.totals)}
          </div>
          <div className="text-xs text-ink-soft">{showDate ? formatDate(d.doc_date) + ' · ' : ''}{time(d.created_at)}</div>
          <div className="text-[11px] text-ink-soft truncate max-w-[120px]">{d.created_by_name}</div>
        </div>
      </div>
    </button>
  );
}

/** Documents grouped by day (newest first), each day with its count and total. */
export function DayGroupedDocs({ docs, loading, onOpen, empty }: {
  docs: Doc[]; loading: boolean; onOpen: (d: Doc) => void; empty?: string;
}) {
  const days = useMemo(() => {
    const m = new Map<string, Doc[]>();
    for (const d of docs) {
      const k = d.doc_date.slice(0, 10);
      if (!m.has(k)) m.set(k, []);
      m.get(k)!.push(d);
    }
    return [...m.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1))
      .map(([day, list]) => [day, list.sort((a, b) => (a.created_at < b.created_at ? 1 : -1))] as const);
  }, [docs]);

  if (loading) return <Skeleton />;
  if (docs.length === 0) return <EmptyState title={empty ?? "Hujjat yo'q"} description="Boshqa oy yoki kunni tanlab ko'ring" />;
  return (
    <div className="space-y-3">
      {days.map(([day, list]) => {
        const live = list.filter((d) => d.status !== 'cancelled');
        return (
          <section key={day}>
            <DayHeader iso={day}>
              {live.length} ta hujjat · <b className="text-ink">{fmtTotals(sumTotals(live.map((d) => d.totals)))}</b>
            </DayHeader>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-2 mt-2">
              {list.map((d) => <DocCard key={d.id} d={d} onOpen={onOpen} />)}
            </div>
          </section>
        );
      })}
    </div>
  );
}
