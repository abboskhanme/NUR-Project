import { useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { AlertTriangle, Camera, CheckCircle2, Paperclip, PackagePlus, Plus, Trash2, Truck, Video } from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { formatDate, formatDateTime, formatMoney, formatQty } from '@/lib/format';
import Select from '@/components/ui/Select';
import { Field, QtyInput, Sheet } from './ui';
import { LocalTile, NewProductSheet, PickedProduct, ProductPicker, UploadQueue, prepareFiles, type QueueItem } from './media';
import {
  ATTACH_ACCEPT, SOURCE_LABEL, errMsg, isImage, isNetworkError, newUuid, parseQty,
  type Doc, type LookupItem, type PendingLoad, type ReceiptSource, type StockRow,
} from './types';

interface Line {
  key: string;
  product_id: string;
  taminot_tx_id?: string;
  expected?: number;
  qty: string;
  weight: string;
  note: string;
  files: File[];
}

let seq = 0;
const newLine = (product_id = ''): Line => ({ key: `n${++seq}`, product_id, qty: '', weight: '', note: '', files: [] });

/** Hidden file input + button; `capture` opens the camera directly on phones. */
function CaptureButton({ accept, capture, multiple, icon, label, onFiles, className }: {
  accept: string; capture?: 'environment'; multiple?: boolean; icon: React.ReactNode; label: string;
  onFiles: (f: File[]) => void; className?: string;
}) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <>
      <button type="button" onClick={() => ref.current?.click()}
              className={cn('btn-action border border-black/10 hover:bg-black/5 !py-2', className)}>
        {icon} {label}
      </button>
      <input ref={ref} type="file" accept={accept} capture={capture} multiple={multiple} className="hidden"
             onChange={async (e) => {
               const picked = Array.from(e.target.files ?? []);
               e.target.value = '';
               if (picked.length) { const ok = await prepareFiles(picked); if (ok.length) onFiles(ok); }
             }} />
    </>
  );
}

/**
 * Kirim — ONE document for the whole load (10–15 different products at once).
 * Every product line: photo from the catalog, counted qty in its unit, optional
 * weight in kg, its own photos. The whole load: photos / video / nakladnoy.
 * With `load` (pending Ta'minot delivery) the counted qty starts EMPTY.
 */
export default function ReceiptModal({ load, products, onClose, onSaved }: {
  load?: PendingLoad | null;
  products: StockRow[];
  onClose: () => void;
  onSaved: (doc: Doc) => void;
}) {
  const qc = useQueryClient();
  const [source, setSource] = useState<ReceiptSource>('supplier');
  const [employeeId, setEmployeeId] = useState('');
  const [deliveredBy, setDeliveredBy] = useState('');
  const [note, setNote] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [saving, setSaving] = useState(false);
  const [clientUuid] = useState(newUuid);           // one per opened form → no duplicates
  const [created, setCreated] = useState<Doc | null>(null);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [upState, setUpState] = useState({ running: false, failed: 0, done: 0 });
  const [tried, setTried] = useState(false);
  const [picking, setPicking] = useState<string | null>(null);   // line key or 'new' (add line)
  const [creating, setCreating] = useState<string | null>(null); // line key the new product goes to
  const [extra, setExtra] = useState<StockRow[]>([]);
  const [lines, setLines] = useState<Line[]>(() => load
    ? load.lines.map((l) => ({
      key: l.taminot_tx_id, product_id: l.product_id, taminot_tx_id: l.taminot_tx_id,
      expected: l.qty, qty: '', weight: '', note: '', files: [],
    }))
    : []);

  const { data: suppliers = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'suppliers'],
    queryFn: () => api.get('/ombor/lookups/suppliers').then((r) => r.data),
  });
  const { data: employees = [] } = useQuery<LookupItem[]>({
    queryKey: ['ombor', 'lookups', 'employees'],
    queryFn: () => api.get('/ombor/lookups/employees').then((r) => r.data),
  });

  // One kirim = one batch; lines may come from different suppliers (each = its product's)
  const { data: allPending = [] } = useQuery<PendingLoad[]>({
    queryKey: ['ombor', 'pending'],
    queryFn: () => api.get('/ombor/pending').then((r) => r.data),
    enabled: source === 'supplier',
  });
  const usedTx = new Set(lines.map((l) => l.taminot_tx_id).filter(Boolean));
  const otherLoads = allPending.filter((g) => g.lines.some((ln) => !usedTx.has(ln.taminot_tx_id)));
  const [addingLoad, setAddingLoad] = useState(false);
  function addLoad(g: PendingLoad) {
    setLines((ls) => [...ls, ...g.lines.filter((ln) => !usedTx.has(ln.taminot_tx_id)).map((ln) => ({
      key: ln.taminot_tx_id, product_id: ln.product_id, taminot_tx_id: ln.taminot_tx_id,
      expected: ln.qty, qty: '', weight: '', note: '', files: [],
    }))]);
    setExtraLoads((x) => [...x, g]);
    setAddingLoad(false);
  }
  const [extraLoads, setExtraLoads] = useState<PendingLoad[]>([]);
  const all = useMemo(() => [...products, ...extra.filter((e) => !products.some((p) => p.product_id === e.product_id))], [products, extra]);
  const byId = useMemo(() => {
    const m = new Map(all.map((p) => [p.product_id, p]));
    for (const g of [...(load ? [load] : []), ...extraLoads]) {
      for (const l of g.lines) {
        if (!m.has(l.product_id)) {
          m.set(l.product_id, {
            product_id: l.product_id, name: l.product_name, unit: l.unit, scope: g.scope as StockRow['scope'],
            supplier_id: g.supplier_id, supplier_name: g.supplier_name, qty: 0, min_qty: 0,
            unit_price: l.unit_price, currency: l.currency, value: 0, status: 'none', moves: 0, archived: true,
          });
        }
      }
    }
    return m;
  }, [all, load, extraLoads]);
  const pickable = useMemo(() => all.filter((p) => !p.archived), [all]);

  const set = (key: string, patch: Partial<Line>) =>
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const lineError = (l: Line) => {
    if (!l.product_id) return true;
    const q = parseQty(l.qty);
    return Number.isNaN(q) || q < 0 || (!l.taminot_tx_id && q === 0);
  };
  const diffCount = lines.filter((l) => l.expected != null && l.qty !== '' && parseQty(l.qty) !== l.expected).length;
  const photoCount = files.length + lines.reduce((a, l) => a + l.files.length, 0);
  const hasPhoto = files.some((f) => isImage(f.type)) || lines.some((l) => l.files.some((f) => isImage(f.type)));

  function choose(p: StockRow) {
    if (picking === 'new') setLines((ls) => [...ls, newLine(p.product_id)]);
    else if (picking) set(picking, { product_id: p.product_id });
    setPicking(null);
  }

  async function save() {
    setTried(true);
    if (!load && source === 'return' && !employeeId) return toast.error('Kim qaytarganini tanlang');
    if (!load && source === 'other' && !note.trim()) return toast.error('Izoh yozing — qayerdan keldi?');
    if (lines.length === 0) return toast.error("Kamida bitta mahsulot qo'shing");
    if (lines.some(lineError)) return toast.error('Har bir mahsulotning sonini kiriting');
    const badW = lines.find((l) => l.weight !== '' && Number.isNaN(parseQty(l.weight)));
    if (badW) return toast.error("Og'irlik noto'g'ri");
    // Evidence is mandatory: at least one PHOTO (of the load or of a product line)
    if (!hasPhoto) {
      document.getElementById('kirim-evidence')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return toast.error("Kamida bitta rasm oling — yuk yoki mahsulot rasmi majburiy", { duration: 5000 });
    }
    setSaving(true);
    try {
      const { data } = await api.post<Doc>('/ombor/receipts', {
        client_uuid: clientUuid,
        source: load ? 'supplier' : source,
        supplier_id: null,
        employee_id: !load && source === 'return' ? employeeId : null,
        delivered_by: deliveredBy.trim() || null,
        note: note.trim() || null,
        lines: lines.map((l) => ({
          product_id: l.product_id, taminot_tx_id: l.taminot_tx_id ?? null,
          qty: parseQty(l.qty), weight_kg: l.weight === '' ? null : parseQty(l.weight),
          note: l.note.trim() || null,
        })),
      }, { timeout: 60_000 });
      qc.invalidateQueries({ queryKey: ['ombor'] });
      onSaved(data);
      // Lines come back in the same order → each line's photos go to that line
      const items: QueueItem[] = [
        ...files.map((file) => ({ file, label: `Umumiy: ${file.name}` })),
        ...lines.flatMap((l, i) => l.files.map((file) => ({
          file, lineId: data.lines?.[i]?.id, label: `${data.lines?.[i]?.product_name ?? ''}: ${file.name}`,
        }))),
      ];
      if (items.length) {
        toast.success(`${data.code} saqlandi — fayllar yuklanmoqda`);
        setQueue(items);
        setCreated(data);
      } else {
        toast.success(`${data.code} qabul qilindi`);
        onClose();
      }
    } catch (e) {
      toast.error(isNetworkError(e)
        ? "Javob kelmadi (internet). «Tasdiqlash»ni qayta bosing — hujjat ikki marta yozilmaydi."
        : errMsg(e), { duration: 7000 });
    } finally {
      setSaving(false);
    }
  }

  if (created) {
    return (
      <Sheet title={`${created.code} — fayllar yuklanmoqda`} icon={<PackagePlus size={18} />} onClose={onClose}
             busy={upState.running} dirty={upState.failed > 0}
             footer={!upState.running ? <button className="btn-primary flex-1 sm:flex-none" onClick={onClose}>Yopish</button> : undefined}>
        <div className="rounded-button bg-success/10 text-success px-3 py-2 text-sm">
          Kirim <b>{created.code}</b> saqlandi. Rasm va videolar yuklanmoqda — oynani yopmang.
          {upState.failed > 0 && !upState.running && <span className="text-danger"> {upState.failed} ta fayl yuklanmadi — qayta yuboring.</span>}
        </div>
        <UploadQueue docType="receipt" docId={created.id} items={queue} onStateChange={setUpState} />
      </Sheet>
    );
  }

  return (
    <>
      <Sheet title={load ? `Kirim (partiya) — ${load.supplier_name}${extraLoads.length ? ` +${extraLoads.length}` : ''}` : 'Yangi kirim (partiya)'}
             icon={<PackagePlus size={18} />} onClose={onClose} wide busy={saving}
             dirty={lines.some((l) => l.qty !== '' || l.files.length > 0) || files.length > 0 || (!load && lines.length > 0)}
             footer={(
               <>
                 <div className="mr-auto self-center text-xs text-ink-soft">
                   {lines.length} xil mahsulot · <span className={hasPhoto ? '' : 'text-danger font-semibold'}>{photoCount} ta rasm/video</span>
                 </div>
                 <button className="btn-ghost" onClick={onClose} disabled={saving}>Bekor qilish</button>
                 <button className="btn-primary flex-1 sm:flex-none" disabled={saving} onClick={save}>
                   <CheckCircle2 size={16} />
                   {saving ? 'Saqlanmoqda...' : 'Tasdiqlash'}
                 </button>
               </>
             )}>
        {load ? (
          <div className="rounded-button bg-primary/5 px-3 py-2 text-sm">
            Ta'minotchi <b>{load.created_by_name || '—'}</b> {formatDateTime(load.created_at)} da kiritgan.
            Har bir mahsulotni <b>o'zingiz sanab</b>, haqiqiy sonini yozing va rasmga oling. Kelmagan bo'lsa — 0.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label="Kirim turi">
              <div className="grid grid-cols-3 gap-1">
                {(Object.keys(SOURCE_LABEL) as ReceiptSource[]).map((s) => (
                  <button key={s} type="button" onClick={() => {
                    if (s === source) return;
                    if (lines.length && !window.confirm("Kirim turi o'zgarsa, kiritilgan mahsulotlar tozalanadi. Davom etilsinmi?")) return;
                    setSource(s); setLines([]);
                  }}
                          className={cn('rounded-button border px-1 py-2 text-xs font-medium',
                            source === s ? 'border-primary bg-primary text-white' : 'border-black/10 hover:bg-black/5')}>
                    {s === 'supplier' ? 'Yetk. beruvchi' : s === 'return' ? 'Qaytarish' : 'Boshqa'}
                  </button>
                ))}
              </div>
            </Field>
            {source === 'return' && (
              <Field label="Kim qaytardi">
                <Select value={employeeId} onChange={setEmployeeId} invalid={tried && !employeeId} searchable
                        options={employees.map((e) => ({ value: e.id, label: e.hint ? `${e.label} — ${e.hint}` : e.label }))}
                        placeholder="Xodimni tanlang" />
              </Field>
            )}
            <Field label="Sana">
              {/* Kirim is always today — the server sets it, it cannot be changed */}
              <div className="input !bg-black/[0.03] text-ink-soft" title="Kirim sanasi avtomatik — bugun">
                Bugun, {formatDate(new Date())}
              </div>
            </Field>
          </div>
        )}

        {/* ---- Product lines ---- */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <div className="text-sm font-semibold">Kelgan mahsulotlar ({lines.length})</div>
            {diffCount > 0 && (
              <span className="badge bg-warning/15 text-warning"><AlertTriangle size={12} className="mr-1" /> {diffCount} ta farq</span>
            )}
          </div>
          {lines.map((l, i) => {
            const p = byId.get(l.product_id);
            const unit = p?.unit ?? '';
            const q = parseQty(l.qty);
            const diff = l.expected != null && l.qty !== '' && !Number.isNaN(q) ? q - l.expected : null;
            return (
              <div key={l.key} className={cn('rounded-card border p-3 space-y-3',
                diff ? 'border-warning/60 bg-warning/5' : tried && lineError(l) ? 'border-danger/50' : 'border-black/10')}>
                <div className="flex items-start gap-2">
                  <span className="text-xs font-semibold text-ink-soft mt-4 w-5 shrink-0">{i + 1}.</span>
                  <div className="flex-1 min-w-0">
                    <PickedProduct p={p} readOnly={!!l.taminot_tx_id} invalid={tried && !l.product_id}
                                   onClick={() => setPicking(l.key)} />
                  </div>
                  {!l.taminot_tx_id && (
                    <button type="button" className="p-2 mt-2 text-danger" title="Olib tashlash"
                            onClick={() => setLines(lines.filter((x) => x.key !== l.key))}>
                      <Trash2 size={18} />
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-[auto_1fr_150px] gap-2 items-end sm:pl-7">
                  {l.expected != null ? (
                    <button type="button" onClick={() => set(l.key, { qty: String(l.expected) })}
                            title="Bosilsa sanalgan miqdorga ko'chiriladi"
                            className="rounded-button bg-black/5 px-3 h-10 text-xs text-left self-end">
                      <span className="text-ink-soft">Kutilgan: </span><b>{formatQty(l.expected, unit)}</b>
                    </button>
                  ) : <span className="hidden sm:block" />}
                  <div>
                    <div className="text-[11px] text-ink-soft mb-0.5">Soni / miqdori{unit ? ` (${unit})` : ''}</div>
                    <QtyInput value={l.qty} onChange={(v) => set(l.key, { qty: v })} unit={unit}
                              invalid={tried && lineError(l)} />
                  </div>
                  <div>
                    <div className="text-[11px] text-ink-soft mb-0.5">Og'irligi (kg)</div>
                    <input inputMode="decimal" value={l.weight} placeholder="ixtiyoriy"
                           onChange={(e) => set(l.key, { weight: e.target.value.replace(/[^\d.,]/g, '') })}
                           className="input !h-10 text-center tabular-nums" />
                  </div>
                </div>
                {diff != null && diff !== 0 && (
                  <div className={cn('sm:pl-7 text-sm font-semibold', diff < 0 ? 'text-danger' : 'text-warning')}>
                    {diff < 0 ? 'Kam keldi' : 'Ortiq keldi'}: {formatQty(Math.abs(diff), unit)}
                  </div>
                )}

                <div className="sm:pl-7 flex flex-wrap items-center gap-2">
                  {l.files.map((f, j) => (
                    <LocalTile key={j} file={f} size={64}
                               onRemove={() => set(l.key, { files: l.files.filter((_, k) => k !== j) })} />
                  ))}
                  <CaptureButton accept="image/*" capture="environment" icon={<Camera size={16} />}
                                 label={l.files.length ? 'Yana rasm' : 'Rasmga olish'}
                                 onFiles={(fs) => set(l.key, { files: [...l.files, ...fs] })} />
                  <input className="input !py-2 text-sm flex-1 min-w-[160px]" placeholder="Izoh (ixtiyoriy)" value={l.note}
                         onChange={(e) => set(l.key, { note: e.target.value })} />
                </div>
              </div>
            );
          })}
          <div className={cn('grid gap-2', source === 'supplier' && otherLoads.length ? 'sm:grid-cols-2' : '')}>
            <button type="button" className="btn-ghost border-2 border-dashed border-primary/30 text-primary w-full !py-3"
                    onClick={() => setPicking('new')}>
              <Plus size={18} /> Mahsulot qo'shish
            </button>
            {source === 'supplier' && otherLoads.length > 0 && (
              <button type="button" className="btn-ghost border-2 border-dashed border-warning/40 text-warning w-full !py-3"
                      onClick={() => setAddingLoad(true)}>
                <Truck size={18} /> Kutilayotgan yukni qo'shish ({otherLoads.length})
              </button>
            )}
          </div>
          {source === 'supplier' && (
            <p className="text-[11px] text-ink-soft flex gap-1.5">
              <AlertTriangle size={12} className="shrink-0 mt-0.5" />
              Bitta partiyada turli yetkazib beruvchilarning mahsulotlari bo'lishi mumkin — har bir qatorda
              o'z yetkazib beruvchisi ko'rsatiladi. Ta'minot kiritgan xaridlarni «Kutilayotgan yukni qo'shish» bilan qo'shing.
            </p>
          )}
        </div>

        {/* ---- Evidence for the whole load ---- */}
        <div id="kirim-evidence" className={cn('rounded-card border p-3 space-y-2',
          tried && !hasPhoto ? 'border-danger bg-danger/5' : 'border-black/10')}>
          <div className="text-sm font-semibold">
            Yukning umumiy rasmi, videosi, nakladnoy
            <span className={cn('ml-2 badge', hasPhoto ? 'bg-success/15 text-success' : 'bg-danger/15 text-danger')}>
              {hasPhoto ? 'Rasm bor ✓' : 'Kamida 1 ta rasm majburiy'}
            </span>
          </div>
          <p className="text-xs text-ink-soft">Mashina, ochilgan yuk, nakladnoy — isbot sifatida saqlanadi (video 150 MB gacha).</p>
          {files.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {files.map((f, j) => <LocalTile key={j} file={f} onRemove={() => setFiles(files.filter((_, k) => k !== j))} />)}
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <CaptureButton accept="image/*" capture="environment" icon={<Camera size={16} />} label="Rasm"
                           onFiles={(fs) => setFiles([...files, ...fs])} />
            <CaptureButton accept="video/*" capture="environment" icon={<Video size={16} />} label="Video"
                           onFiles={(fs) => setFiles([...files, ...fs])} />
            <CaptureButton accept={ATTACH_ACCEPT} multiple icon={<Paperclip size={16} />} label="Galereyadan"
                           onFiles={(fs) => setFiles([...files, ...fs])} />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Kim olib keldi (haydovchi, mashina)">
            <input className="input" value={deliveredBy} onChange={(e) => setDeliveredBy(e.target.value)}
                   placeholder="Ism, mashina raqami" />
          </Field>
          <Field label={!load && source === 'other' ? 'Izoh (majburiy)' : 'Izoh'}>
            <input className={cn('input', tried && !load && source === 'other' && !note.trim() && '!border-danger')}
                   value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>

        {load && (
          <div className="text-xs text-ink-soft">
            Xarid summasi: {load.lines.map((l) => formatMoney(l.qty * l.unit_price, l.currency)).join(' + ')}
          </div>
        )}
      </Sheet>

      {addingLoad && (
        <Sheet title="Kutilayotgan yukni partiyaga qo'shish" icon={<Truck size={18} />} onClose={() => setAddingLoad(false)}>
          <div className="space-y-2">
            {otherLoads.map((g) => (
              <button key={g.key} type="button" onClick={() => addLoad(g)}
                      className="w-full text-left rounded-button border border-primary/30 bg-primary/[0.03] p-3 hover:bg-primary/[0.06]">
                <div className="font-semibold">{g.supplier_name}</div>
                <div className="text-xs text-ink-soft">{formatDateTime(g.created_at)} · {g.created_by_name || '—'}</div>
                <div className="text-sm text-ink-soft mt-1">
                  {g.lines.filter((ln) => !usedTx.has(ln.taminot_tx_id)).map((ln) => `${ln.product_name} — ${formatQty(ln.qty, ln.unit)}`).join(' · ')}
                </div>
              </button>
            ))}
          </div>
        </Sheet>
      )}
      {picking && (
        <ProductPicker products={pickable} onPick={choose} onClose={() => setPicking(null)}
                       onCreate={() => { setCreating(picking); setPicking(null); }} />
      )}
      {creating && (
        <NewProductSheet suppliers={suppliers}
                         onClose={() => setCreating(null)}
                         onCreated={(p) => {
                           setExtra((x) => [...x, p]);
                           if (creating === 'new') setLines((ls) => [...ls, newLine(p.product_id)]);
                           else set(creating, { product_id: p.product_id });
                           setCreating(null);
                           qc.invalidateQueries({ queryKey: ['ombor', 'stock'] });
                         }} />
      )}
    </>
  );
}
