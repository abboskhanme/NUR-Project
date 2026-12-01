import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { CheckCircle2, ClipboardList, Eye, EyeOff, Save, Search } from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { formatMoney, formatQty } from '@/lib/format';
import { usePermissions } from '@/lib/permissions';
import Select from '@/components/ui/Select';
import ConfirmModal from '@/components/ui/ConfirmModal';
import { Field, QtyInput, Sheet, Skeleton } from './ui';
import { errMsg, parseQty, type Doc, type LookupItem } from './types';

/** Start a count: which products (scope / supplier / all) and who is responsible. */
export function CountCreateModal({ onClose, onCreated }: {
  onClose: () => void;
  onCreated: (doc: Doc) => void;
}) {
  const [scope, setScope] = useState('');
  const [supplierId, setSupplierId] = useState('');
  const [responsible, setResponsible] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const { data: employees = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'employees'],
    queryFn: () => api.get('/ombor/lookups/employees').then((r) => r.data),
  });
  const { data: suppliers = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'suppliers'],
    queryFn: () => api.get('/ombor/lookups/suppliers').then((r) => r.data),
  });

  async function create() {
    setBusy(true);
    try {
      const { data } = await api.post<Doc>('/ombor/counts', {
        scope: scope || null, supplier_id: supplierId || null,
        responsible_employee_id: responsible || null, note: note.trim() || null,
      });
      toast.success(`${data.code} ochildi — ${data.line_count} ta mahsulot`);
      onCreated(data);
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet title="Yangi inventarizatsiya" icon={<ClipboardList size={18} />} onClose={onClose}
           footer={(
             <>
               <button className="btn-ghost" onClick={onClose}>Bekor qilish</button>
               <button className="btn-primary flex-1 sm:flex-none" disabled={busy} onClick={create}>Boshlash</button>
             </>
           )}>
      <p className="text-sm text-ink-soft">
        Tanlangan mahsulotlar ro'yxati ochiladi. Ularni sanab, haqiqiy sonini kiritasiz — sanash davomida
        saqlab borish mumkin. Tasdiqlanganda farq qoldiqqa yoziladi, kamomad mas'ul xodim nomiga tushadi.
      </p>
      <Field label="Ta'minot turi">
        <div className="grid grid-cols-3 gap-1.5">
          {[['', 'Hammasi'], ['ichki', 'Ichki'], ['tashqi', 'Tashqi']].map(([v, l]) => (
            <button key={v} type="button" onClick={() => { setScope(v); setSupplierId(''); }}
                    className={cn('rounded-button border px-2 py-2 text-sm font-medium',
                      scope === v ? 'border-primary bg-primary text-white' : 'border-black/10 hover:bg-black/5')}>
              {l}
            </button>
          ))}
        </div>
      </Field>
      <Field label="Yetkazib beruvchi (ixtiyoriy)">
        <Select value={supplierId} onChange={setSupplierId} allowEmpty emptyLabel="— hammasi —" placeholder="— hammasi —"
                options={suppliers.filter((s) => !scope || s.hint === scope).map((s) => ({ value: s.id, label: s.label }))} />
      </Field>
      <Field label="Mas'ul xodim (kamomad kimga yoziladi)">
        <Select value={responsible} onChange={setResponsible} allowEmpty emptyLabel="— ko'rsatilmagan —" placeholder="— ko'rsatilmagan —" searchable
                options={employees.map((e) => ({ value: e.id, label: e.hint ? `${e.label} — ${e.hint}` : e.label }))} />
      </Field>
      <Field label="Izoh">
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Masalan: oylik sanoq, 1-sklad" />
      </Field>
    </Sheet>
  );
}

/**
 * Count editor. Blind by default: the system qty is hidden so counters write
 * what they SEE; approvers can reveal it.
 */
export default function CountModal({ id, onClose }: { id: string; onClose: () => void }) {
  const qc = useQueryClient();
  const { can } = usePermissions();
  const canWrite = can('ombor:write');
  const canApprove = can('ombor:approve');
  const { user, isSuperadmin } = usePermissions();
  const [values, setValues] = useState<Record<string, string>>({});
  const [touched, setTouched] = useState<Set<string>>(new Set());   // lines edited here, not yet saved
  const dirty = touched.size > 0;
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState('');
  const [reveal, setReveal] = useState(false);
  const [search, setSearch] = useState('');
  const [onlyEmpty, setOnlyEmpty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const { data: doc, isLoading } = useQuery<Doc>({
    queryKey: ['ombor', 'doc', 'count', id],
    queryFn: () => api.get(`/ombor/counts/${id}`).then((r) => r.data),
  });

  useEffect(() => {
    if (!doc?.lines) return;
    // Server values (incl. other counters' saves) — but never over lines edited here
    setValues((prev) => {
      const v: Record<string, string> = {};
      for (const l of doc.lines!) {
        v[l.product_id] = touched.has(l.product_id) ? (prev[l.product_id] ?? '') : (l.diff != null ? String(l.qty) : '');
      }
      return v;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc]);

  const lines = doc?.lines ?? [];
  const counted = lines.filter((l) => (values[l.product_id] ?? '') !== '').length;
  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return lines.filter((l) => (!q || l.product_name.toLowerCase().includes(q))
      && (!onlyEmpty || (values[l.product_id] ?? '') === ''));
  }, [lines, search, onlyEmpty, values]);

  const shortageNow = useMemo(() => {
    const acc: Record<string, number> = {};
    for (const l of lines) {
      const v = parseQty(values[l.product_id] ?? '');
      if (Number.isNaN(v) || l.expected_qty == null) continue;
      const d = v - l.expected_qty;
      if (d < 0) acc[l.currency] = (acc[l.currency] ?? 0) + -d * l.unit_price;
    }
    return Object.entries(acc);
  }, [lines, values]);

  async function save(silent = false) {
    if (!doc) return false;
    const bad = lines.find((l) => {
      const raw = values[l.product_id] ?? '';
      return raw !== '' && (Number.isNaN(parseQty(raw)) || parseQty(raw) < 0);
    });
    if (bad) { toast.error(`«${bad.product_name}» miqdori noto'g'ri`); return false; }
    setBusy(true);
    try {
      // Only the lines edited here — two people counting different shelves never wipe each other
      await api.patch(`/ombor/counts/${id}`, {
        merge: true,
        lines: lines.filter((l) => touched.has(l.product_id)).map((l) => {
          const raw = values[l.product_id] ?? '';
          return { product_id: l.product_id, counted_qty: raw === '' ? null : parseQty(raw), note: l.note ?? null };
        }),
      });
      setTouched(new Set());
      if (!silent) toast.success('Saqlandi');
      await qc.invalidateQueries({ queryKey: ['ombor'] });
      return true;
    } catch (e) {
      toast.error(errMsg(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (dirty && !(await save(true))) return;
    setBusy(true);
    try {
      const { data } = await api.post<Doc>(`/ombor/counts/${id}/confirm`);
      toast.success(data.shortage.length ? `Tasdiqlandi. Kamomad: ${data.shortage.map((s) => formatMoney(s.amount, s.currency)).join(', ')}` : 'Tasdiqlandi — farq yo\'q');
      qc.invalidateQueries({ queryKey: ['ombor'] });
      setConfirming(false);
      onClose();
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  const editable = doc?.status === 'draft' && canWrite;
  const close = onClose;

  async function cancelCount() {
    if (reason.trim().length < 3) { toast.error('Sababini yozing'); return; }
    setBusy(true);
    try {
      await api.post(`/ombor/counts/${id}/cancel`, { reason: reason.trim() });
      toast.success(doc?.status === 'confirmed' ? 'Storno qilindi' : 'Sanoq bekor qilindi');
      qc.invalidateQueries({ queryKey: ['ombor'] });
      onClose();
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet title={doc ? `Inventarizatsiya ${doc.code}` : 'Inventarizatsiya'} icon={<ClipboardList size={18} />}
           onClose={close} wide dirty={dirty} busy={busy}
           footer={editable ? (
             <>
               <div className="mr-auto self-center text-sm">
                 Sanaldi: <b>{counted}</b> / {lines.length}
               </div>
               <button className="btn-ghost border border-black/10" disabled={busy || !dirty} onClick={() => save()}>
                 <Save size={16} /> Saqlash
               </button>
               {canApprove && (
                 <button className="btn-primary" disabled={busy || counted < lines.length}
                         title={counted < lines.length ? 'Avval hammasini sanang' : undefined}
                         onClick={() => setConfirming(true)}>
                   <CheckCircle2 size={16} /> Tasdiqlash
                 </button>
               )}
             </>
           ) : undefined}>
      {isLoading || !doc ? <Skeleton rows={6} /> : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-2 flex-1 min-w-[180px] bg-white border border-black/10 rounded-button px-3 py-2">
              <Search size={16} className="text-ink/40" />
              <input placeholder="Mahsulot qidirish..." value={search} onChange={(e) => setSearch(e.target.value)}
                     className="bg-transparent outline-none flex-1 text-sm min-w-0" />
            </div>
            <button type="button" onClick={() => setOnlyEmpty(!onlyEmpty)}
                    className={cn('btn-action border', onlyEmpty ? 'border-primary bg-primary/10 text-primary' : 'border-black/10')}>
              Sanalmaganlar
            </button>
            {canApprove && (
              <button type="button" onClick={() => setReveal(!reveal)} className="btn-action border border-black/10">
                {reveal ? <EyeOff size={14} /> : <Eye size={14} />} Tizim qoldig'i
              </button>
            )}
          </div>
          {doc.employee_name && <div className="text-sm text-ink-soft">Mas'ul: <b className="text-ink">{doc.employee_name}</b></div>}
          {reveal && shortageNow.length > 0 && (
            <div className="rounded-button bg-danger/10 text-danger px-3 py-2 text-sm">
              Hozirgi kamomad: <b>{shortageNow.map(([c, v]) => formatMoney(v, c)).join(' · ')}</b>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {visible.map((l) => {
              const raw = values[l.product_id] ?? '';
              const v = parseQty(raw);
              const diff = reveal && l.expected_qty != null && raw !== '' && !Number.isNaN(v) ? v - l.expected_qty : null;
              return (
                <div key={l.id} className={cn('rounded-button border p-3',
                  raw === '' ? 'border-black/10' : 'border-success/40 bg-success/5')}>
                  <div className="flex items-start justify-between gap-2">
                    <div className="font-medium text-sm">{l.product_name}</div>
                    {reveal && l.expected_qty != null && (
                      <span className="text-xs text-ink-soft whitespace-nowrap">Tizimda: {formatQty(l.expected_qty, l.unit)}</span>
                    )}
                  </div>
                  <div className="mt-2 flex items-center gap-2">
                    <div className="flex-1">
                      {editable ? (
                        <QtyInput value={raw} unit={l.unit}
                                  onChange={(x) => {
                                    setValues((v) => ({ ...v, [l.product_id]: x }));
                                    setTouched((t) => new Set(t).add(l.product_id));
                                  }} />
                      ) : (
                        <div className="text-sm">Sanaldi: <b>{formatQty(l.qty, l.unit)}</b></div>
                      )}
                    </div>
                    {diff != null && diff !== 0 && (
                      <span className={cn('badge', diff < 0 ? 'bg-danger/15 text-danger' : 'bg-warning/15 text-warning')}>
                        {diff > 0 ? '+' : ''}{formatQty(diff)}
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
          {visible.length === 0 && <div className="text-sm text-ink-soft text-center py-6">Hech narsa topilmadi</div>}
          {canApprove && doc.status !== 'cancelled'
            && !(doc.status === 'confirmed' && doc.created_by_id === user?.id && !isSuperadmin) && (
            cancelling ? (
              <div className="rounded-button border border-danger/30 bg-danger/5 p-3 space-y-2">
                <div className="text-sm font-semibold text-danger">
                  {doc.status === 'confirmed' ? 'Storno — farqlar qoldiqdan qaytariladi' : 'Sanoqni bekor qilish'}
                </div>
                <textarea className="input" rows={2} placeholder="Sabab (majburiy)" value={reason} onChange={(e) => setReason(e.target.value)} />
                <div className="flex gap-2 justify-end">
                  <button className="btn-ghost" onClick={() => setCancelling(false)}>Orqaga</button>
                  <button className="btn-danger" disabled={busy} onClick={cancelCount}>Tasdiqlash</button>
                </div>
              </div>
            ) : (
              <button className="btn-ghost text-danger border border-danger/30" onClick={() => setCancelling(true)}>
                {doc.status === 'confirmed' ? 'Storno' : 'Sanoqni bekor qilish'}
              </button>
            )
          )}
        </>
      )}
      <ConfirmModal open={confirming} variant="primary" loading={busy}
                    title="Inventarizatsiyani tasdiqlash"
                    message="Sanalgan miqdorlar qoldiq sifatida yoziladi, farq kamomad/ortiqcha bo'lib hisobotga tushadi. Tasdiqlangandan keyin o'zgartirib bo'lmaydi (faqat storno)."
                    confirmText="Tasdiqlash" onConfirm={confirm} onCancel={() => setConfirming(false)} />
    </Sheet>
  );
}
