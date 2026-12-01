import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { CheckCircle2, PackageMinus, Plus, Trash2 } from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { formatMoney, formatQty } from '@/lib/format';
import Select from '@/components/ui/Select';
import DateInput from '@/components/ui/DateInput';
import { AttachPicker, Field, QtyInput, Sheet } from './ui';
import { PickedProduct, ProductPicker } from './media';
import {
  PURPOSE_LABEL, errMsg, isNetworkError, isoDate, newUuid, parseQty, uploadAttachments,
  type Doc, type IssuePurpose, type LookupItem, type StockRow,
} from './types';

interface Line { key: string; product_id: string; qty: string; note: string }
let seq = 0;
const newLine = (): Line => ({ key: `i${++seq}`, product_id: '', qty: '', note: '' });

/** Chiqim — parts handed to a NAMED employee, with a purpose. Never more than in stock. */
export default function IssueModal({ products, onClose, onSaved }: {
  products: StockRow[];
  onClose: () => void;
  onSaved: (doc: Doc) => void;
}) {
  const [employeeId, setEmployeeId] = useState('');
  const [purpose, setPurpose] = useState<IssuePurpose>('production');
  const [ticketId, setTicketId] = useState('');
  const [orderId, setOrderId] = useState('');
  const [docDate, setDocDate] = useState(isoDate(new Date()));
  const [note, setNote] = useState('');
  const [lines, setLines] = useState<Line[]>([newLine()]);
  const [files, setFiles] = useState<File[]>([]);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [picking, setPicking] = useState<string | null>(null);
  const [clientUuid] = useState(newUuid);

  const { data: employees = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'employees'],
    queryFn: () => api.get('/ombor/lookups/employees').then((r) => r.data),
  });
  const { data: tickets = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'tickets'],
    queryFn: () => api.get('/ombor/lookups/tickets').then((r) => r.data),
    enabled: purpose === 'service',
  });
  const { data: orders = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'orders'],
    queryFn: () => api.get('/ombor/lookups/orders').then((r) => r.data),
    enabled: purpose === 'order',
  });

  const inStock = useMemo(() => products.filter((p) => p.qty > 0), [products]);
  const byId = useMemo(() => new Map(products.map((p) => [p.product_id, p])), [products]);

  // Same product on several lines is summed against stock (the backend does the same)
  const used = useMemo(() => {
    const m = new Map<string, number>();
    for (const l of lines) {
      const q = parseQty(l.qty);
      if (l.product_id && !Number.isNaN(q)) m.set(l.product_id, (m.get(l.product_id) ?? 0) + q);
    }
    return m;
  }, [lines]);

  const set = (key: string, patch: Partial<Line>) =>
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  const over = (l: Line) => {
    const p = byId.get(l.product_id);
    return !!p && (used.get(l.product_id) ?? 0) > p.qty;
  };
  const lineError = (l: Line) => {
    const q = parseQty(l.qty);
    return !l.product_id || Number.isNaN(q) || q <= 0 || over(l);
  };

  const total = useMemo(() => {
    const acc: Record<string, number> = {};
    for (const l of lines) {
      const p = byId.get(l.product_id);
      const q = parseQty(l.qty);
      if (p && !Number.isNaN(q)) acc[p.currency] = (acc[p.currency] ?? 0) + q * p.unit_price;
    }
    return Object.entries(acc).filter(([, v]) => v > 0);
  }, [lines, byId]);

  async function save() {
    setTried(true);
    if (!employeeId) return toast.error('Kimga berilayotganini tanlang');
    if (purpose === 'other' && !note.trim()) return toast.error('Nima uchun berilayotganini yozing');
    if (lines.some(lineError)) return toast.error("Qatorlarni tekshiring — miqdor qoldiqdan oshmasin");
    setSaving(true);
    try {
      const { data } = await api.post<Doc>('/ombor/issues', {
        client_uuid: clientUuid,
        employee_id: employeeId, purpose, doc_date: docDate,
        service_ticket_id: purpose === 'service' && ticketId ? ticketId : null,
        order_id: purpose === 'order' && orderId ? orderId : null,
        note: note.trim() || null,
        lines: lines.map((l) => ({ product_id: l.product_id, qty: parseQty(l.qty), note: l.note.trim() || null })),
      }, { timeout: 60_000 });
      const failed = files.length ? await uploadAttachments('issue', data.id, files) : 0;
      if (failed) toast.error(`${failed} ta fayl yuklanmadi`);
      toast.success(`${data.code} — chiqim yozildi`);
      onSaved(data);
      onClose();
    } catch (e) {
      toast.error(isNetworkError(e)
        ? "Javob kelmadi (internet). «Berildi»ni qayta bosing — chiqim ikki marta yozilmaydi."
        : errMsg(e), { duration: 7000 });
    } finally {
      setSaving(false);
    }
  }

  return (
    <Sheet title="Yangi chiqim" icon={<PackageMinus size={18} />} onClose={onClose} wide busy={saving}
           dirty={!!employeeId || lines.some((l) => l.product_id || l.qty) || files.length > 0}
           footer={(
             <>
               {total.length > 0 && (
                 <div className="mr-auto self-center text-sm">
                   Jami: <b>{total.map(([c, v]) => formatMoney(v, c)).join(' · ')}</b>
                 </div>
               )}
               <button className="btn-ghost" onClick={onClose}>Bekor qilish</button>
               <button className="btn-primary flex-1 sm:flex-none" disabled={saving} onClick={save}>
                 <CheckCircle2 size={16} /> {saving ? 'Saqlanmoqda...' : 'Berildi'}
               </button>
             </>
           )}>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="Kimga berildi">
          <Select value={employeeId} onChange={setEmployeeId} invalid={tried && !employeeId} searchable
                  options={employees.map((e) => ({ value: e.id, label: e.hint ? `${e.label} — ${e.hint}` : e.label }))}
                  placeholder="Xodimni tanlang" />
        </Field>
        <Field label="Sana">
          <DateInput value={docDate} onChange={setDocDate} />
        </Field>
      </div>

      <Field label="Nima uchun">
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
          {(Object.keys(PURPOSE_LABEL) as IssuePurpose[]).map((p) => (
            <button key={p} type="button" onClick={() => setPurpose(p)}
                    className={cn('rounded-button border px-2 py-2 text-sm font-medium',
                      purpose === p ? 'border-primary bg-primary text-white' : 'border-black/10 hover:bg-black/5')}>
              {PURPOSE_LABEL[p]}
            </button>
          ))}
        </div>
      </Field>

      {purpose === 'service' && (
        <Field label="Servis arizasi (ixtiyoriy)">
          <Select value={ticketId} onChange={setTicketId} allowEmpty emptyLabel="— tanlanmagan —" placeholder="— tanlanmagan —" searchable
                  options={tickets.map((t) => ({ value: t.id, label: t.label }))} />
        </Field>
      )}
      {purpose === 'order' && (
        <Field label="Buyurtma (ixtiyoriy)">
          <Select value={orderId} onChange={setOrderId} allowEmpty emptyLabel="— tanlanmagan —" placeholder="— tanlanmagan —" searchable
                  options={orders.map((o) => ({ value: o.id, label: o.label }))} />
        </Field>
      )}

      <div className="space-y-2">
        <div className="text-sm font-semibold">Mahsulotlar ({lines.length})</div>
        {lines.map((l, i) => {
          const p = byId.get(l.product_id);
          const left = p ? p.qty - (used.get(l.product_id) ?? 0) : null;
          return (
            <div key={l.key} className={cn('rounded-button border p-3 space-y-2',
              tried && lineError(l) ? 'border-danger/50' : 'border-black/10')}>
              <div className="flex items-start gap-2">
                <span className="text-xs text-ink-soft mt-2.5 w-5 shrink-0">{i + 1}.</span>
                <div className="flex-1 min-w-0">
                  <PickedProduct p={p} invalid={tried && !l.product_id} onClick={() => setPicking(l.key)} />
                </div>
                {lines.length > 1 && (
                  <button type="button" className="p-2 mt-2 text-danger" onClick={() => setLines(lines.filter((x) => x.key !== l.key))}>
                    <Trash2 size={16} />
                  </button>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2 sm:pl-7">
                <div className="flex-1 min-w-[200px]">
                  <QtyInput value={l.qty} onChange={(v) => set(l.key, { qty: v })} unit={p?.unit}
                            invalid={tried && lineError(l)} />
                </div>
                {p && (
                  <span className={cn('text-xs', left != null && left < 0 ? 'text-danger font-semibold' : 'text-ink-soft')}>
                    {left != null && left < 0
                      ? `Omborda faqat ${formatQty(p.qty, p.unit)}`
                      : `Qoladi: ${formatQty(left ?? 0, p.unit)}`}
                  </span>
                )}
              </div>
            </div>
          );
        })}
        <button type="button" className="btn-ghost border border-dashed border-black/15 w-full"
                onClick={() => setLines([...lines, newLine()])}>
          <Plus size={16} /> Mahsulot qo'shish
        </button>
      </div>

      <Field label={purpose === 'other' ? 'Izoh (majburiy)' : 'Izoh'}>
        <input className={cn('input', tried && purpose === 'other' && !note.trim() && '!border-danger')}
               value={note} onChange={(e) => setNote(e.target.value)} placeholder="Masalan: 3-sex, OPTIMA 400 yig'ish" />
      </Field>
      <Field label="Rasm / imzo varaqasi (ixtiyoriy)">
        <AttachPicker files={files} onChange={setFiles} />
      </Field>
      {picking && (
        <ProductPicker products={inStock} onClose={() => setPicking(null)}
                       onPick={(p) => { set(picking, { product_id: p.product_id }); setPicking(null); }} />
      )}
    </Sheet>
  );
}
