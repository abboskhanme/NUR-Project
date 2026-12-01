// Photos / videos behind JWT: fetched as blobs, cached as object URLs.
import { useEffect, useMemo, useRef, useState } from 'react';
import toast from 'react-hot-toast';
import { Camera, Check, FileText, ImageOff, Package, Play, Plus, Search, X } from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { formatQty } from '@/lib/format';
import Select from '@/components/ui/Select';
import { Field, Sheet, useLayer } from './ui';
import { UNITS, errMsg, isImage, isVideo, type AttachmentOut, type LookupItem, type StockRow } from './types';

// Small images (thumbnails, photos) are cached for the session; big files
// (video, pdf) are fetched per view and released when the viewer closes —
// a phone must not keep several 150 MB videos in memory.
const cache = new Map<string, Promise<string>>();
const MAX_CACHED = 120;

/** Object URL for a protected API path. `cacheable=false` → revoked on unmount. */
export function useBlobUrl(path: string | null, cacheable = true): { url: string | null; failed: boolean } {
  const [state, setState] = useState<{ url: string | null; failed: boolean }>({ url: null, failed: false });
  useEffect(() => {
    let alive = true;
    if (!path) { setState({ url: null, failed: false }); return; }
    if (!cacheable) {
      let own: string | null = null;
      api.get(path, { responseType: 'blob', timeout: 0 })
        .then((r) => { own = URL.createObjectURL(r.data); if (alive) setState({ url: own, failed: false }); else URL.revokeObjectURL(own); })
        .catch(() => alive && setState({ url: null, failed: true }));
      return () => { alive = false; if (own) URL.revokeObjectURL(own); };
    }
    let p = cache.get(path);
    if (!p) {
      if (cache.size >= MAX_CACHED) {
        const [k, old] = cache.entries().next().value as [string, Promise<string>];
        cache.delete(k);
        old.then((u) => URL.revokeObjectURL(u)).catch(() => undefined);
      }
      p = api.get(path, { responseType: 'blob' }).then((r) => URL.createObjectURL(r.data));
      p.catch(() => cache.delete(path!));
      cache.set(path, p);
    }
    p.then((u) => alive && setState({ url: u, failed: false })).catch(() => alive && setState({ url: null, failed: true }));
    return () => { alive = false; };
  }, [path, cacheable]);
  return state;
}

// ---------------------------------------------------------------------------
// Picking files: size limits checked at once, photos shrunk before upload
export const MAX_VIDEO_MB = 150;
export const MAX_FILE_MB = 15;
const PHOTO_MAX_SIDE = 1600;

async function shrinkPhoto(file: File): Promise<File> {
  if (file.size < 500 * 1024) return file;
  let bmp: ImageBitmap;
  try {
    bmp = await createImageBitmap(file, { imageOrientation: 'from-image' } as ImageBitmapOptions);
  } catch {
    return file; // e.g. HEIC in Chrome — send as is, the server keeps it
  }
  const k = Math.min(1, PHOTO_MAX_SIDE / Math.max(bmp.width, bmp.height));
  const c = document.createElement('canvas');
  c.width = Math.round(bmp.width * k);
  c.height = Math.round(bmp.height * k);
  c.getContext('2d')!.drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close();
  const blob: Blob | null = await new Promise((res) => c.toBlob(res, 'image/jpeg', 0.85));
  if (!blob || blob.size >= file.size) return file;
  return new File([blob], file.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg', lastModified: file.lastModified });
}

/** Validates and prepares picked files; rejected ones are reported with a toast. */
export async function prepareFiles(files: File[]): Promise<File[]> {
  const out: File[] = [];
  for (const f of files) {
    const mb = f.size / 1024 / 1024;
    if (isVideo(f.type)) {
      if (mb > MAX_VIDEO_MB) {
        toast.error(`«${f.name}» ${Math.round(mb)} MB — video ${MAX_VIDEO_MB} MB dan oshmasin. Qisqaroq oling.`, { duration: 6000 });
        continue;
      }
      out.push(f);
    } else if (isImage(f.type) || /\.(heic|heif)$/i.test(f.name)) {
      const small = await shrinkPhoto(f);
      if (small.size / 1024 / 1024 > MAX_FILE_MB) { toast.error(`«${f.name}» juda katta rasm`); continue; }
      out.push(small);
    } else if (f.type === 'application/pdf') {
      if (mb > MAX_FILE_MB) { toast.error(`«${f.name}» ${MAX_FILE_MB} MB dan katta`); continue; }
      out.push(f);
    } else {
      toast.error(`«${f.name}» — bu turdagi fayl qabul qilinmaydi`);
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Upload queue: shown AFTER the document is saved — every file with its status,
// failed ones can be retried; nothing is lost silently.
export interface QueueItem { file: File; lineId?: string | null; label?: string }
type QState = 'wait' | 'up' | 'done' | 'fail';
// Status per File survives a remount of the queue → a file is never sent twice
const fileState = new WeakMap<File, { s: QState; pct: number }>();

export function UploadQueue({ docType, docId, items, onStateChange }: {
  docType: 'receipt' | 'issue' | 'count'; docId: string; items: QueueItem[];
  onStateChange: (s: { running: boolean; failed: number; done: number }) => void;
}) {
  const [st, setStRaw] = useState<{ s: QState; pct: number }[]>(() => items.map((it) => {
    const k = fileState.get(it.file);
    return k && (k.s === 'done' || k.s === 'fail') ? k : { s: 'wait', pct: 0 };
  }));
  const setSt = (fn: (x: { s: QState; pct: number }[]) => { s: QState; pct: number }[]) =>
    setStRaw((x) => {
      const next = fn(x);
      next.forEach((v, i) => fileState.set(items[i].file, v));
      return next;
    });
  const ctrl = useRef<AbortController | null>(null);
  const report = useRef(onStateChange);
  report.current = onStateChange;

  async function run(indexes: number[]) {
    // Each run owns its controller: an aborted run (unmount / StrictMode remount)
    // must stop completely, never continue with the next run's controller.
    const own = new AbortController();
    ctrl.current = own;
    for (const i of indexes) {
      if (own.signal.aborted) return;
      const it = items[i];
      setSt((x) => x.map((v, j) => (j === i ? { s: 'up', pct: 0 } : v)));
      const fd = new FormData();
      fd.append('file', it.file);
      if (it.lineId) fd.append('line_id', it.lineId);
      try {
        await api.post(`/ombor/${docType}/${docId}/attachments`, fd, {
          headers: { 'Content-Type': 'multipart/form-data' },
          signal: own.signal,
          // ≥ 2 min, and at least 30 KB/s for big videos on a slow mobile network
          timeout: Math.max(120_000, Math.round((it.file.size / 30_000) * 1000)),
          onUploadProgress: (e) => setSt((x) => x.map((v, j) => (j === i ? { s: 'up', pct: Math.round(((e.loaded ?? 0) / (e.total || it.file.size)) * 100) } : v))),
        });
        setSt((x) => x.map((v, j) => (j === i ? { s: 'done', pct: 100 } : v)));
      } catch {
        if (own.signal.aborted) return;
        setSt((x) => x.map((v, j) => (j === i ? { s: 'fail', pct: 0 } : v)));
      }
    }
  }

  useEffect(() => {
    run(items.map((it, i) => ({ it, i })).filter(({ it }) => {
      const k = fileState.get(it.file);
      return !k || (k.s !== 'done' && k.s !== 'fail');
    }).map(({ i }) => i));
    return () => ctrl.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    report.current({
      running: st.some((x) => x.s === 'up' || x.s === 'wait'),
      failed: st.filter((x) => x.s === 'fail').length,
      done: st.filter((x) => x.s === 'done').length,
    });
  }, [st]);

  const failed = st.map((x, i) => (x.s === 'fail' ? i : -1)).filter((i) => i >= 0);
  return (
    <div className="space-y-2">
      {items.map((it, i) => (
        <div key={i} className="flex items-center gap-3 rounded-button border border-black/10 p-2">
          <LocalTile file={it.file} size={48} />
          <div className="flex-1 min-w-0">
            <div className="text-sm truncate">{it.label || it.file.name}</div>
            <div className="h-1.5 rounded-full bg-black/5 mt-1 overflow-hidden">
              <div className={cn('h-full rounded-full transition-all', st[i].s === 'fail' ? 'bg-danger' : st[i].s === 'done' ? 'bg-success' : 'bg-primary')}
                   style={{ width: `${st[i].s === 'fail' ? 100 : st[i].pct}%` }} />
            </div>
          </div>
          <span className={cn('text-xs w-20 text-right shrink-0', st[i].s === 'fail' ? 'text-danger' : st[i].s === 'done' ? 'text-success' : 'text-ink-soft')}>
            {st[i].s === 'done' ? 'Yuklandi' : st[i].s === 'fail' ? 'Xato' : st[i].s === 'up' ? `${st[i].pct}%` : 'Navbatda'}
          </span>
        </div>
      ))}
      {failed.length > 0 && !st.some((x) => x.s === 'up') && (
        <button type="button" className="btn-primary w-full" onClick={() => run(failed)}>
          {failed.length} ta faylni qayta yuborish
        </button>
      )}
    </div>
  );
}

export const productPhotoPath = (id: string, v?: string | null) => (v ? `/ombor/products/${id}/photo?v=${v}` : null);

/** Product photo thumbnail; with `onUpload` a tap opens the camera to (re)take it. */
export function ProductThumb({ id, v, size = 48, onUploaded, className }: {
  id: string; v?: string | null; size?: number; onUploaded?: () => void; className?: string;
}) {
  const { url } = useBlobUrl(productPhotoPath(id, v));
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);

  async function upload(raw: File) {
    setBusy(true);
    try {
      const [f] = await prepareFiles([raw]);
      if (!f) return;
      const fd = new FormData();
      fd.append('file', f);
      await api.put(`/ombor/products/${id}/photo`, fd, { headers: { 'Content-Type': 'multipart/form-data' } });
      toast.success('Rasm saqlandi');
      onUploaded?.();
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  const box = (
    <div className={cn('relative shrink-0 rounded-button overflow-hidden bg-black/5 flex items-center justify-center', className)}
         style={{ width: size, height: size }}>
      {url ? <img src={url} alt="" className="w-full h-full object-cover" />
        : <Package size={size * 0.45} className="text-ink/25" />}
      {onUploaded && (
        <span className={cn('absolute bottom-0 right-0 bg-primary text-white rounded-tl-md p-0.5', busy && 'animate-pulse')}>
          <Camera size={Math.max(10, size * 0.22)} />
        </span>
      )}
    </div>
  );
  if (!onUploaded) return box;
  return (
    <button type="button" title="Rasmga olish" onClick={(e) => { e.stopPropagation(); input.current?.click(); }}>
      {box}
      <input ref={input} type="file" accept="image/*" capture="environment" className="hidden"
             onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ''; }} />
    </button>
  );
}

/** One attachment: image thumb / video tile / file chip; tap opens the viewer. */
export function MediaTile({ a, size = 84, onOpen, onDelete }: {
  a: AttachmentOut; size?: number; onOpen: (a: AttachmentOut) => void; onDelete?: (a: AttachmentOut) => void;
}) {
  const { url, failed } = useBlobUrl(isImage(a.content_type) ? `/ombor/attachments/${a.id}` : null);
  const [broken, setBroken] = useState(false);
  return (
    <div className="relative shrink-0">
    <button type="button" onClick={() => onOpen(a)} title={a.filename}
            className="relative shrink-0 rounded-button overflow-hidden bg-black/5 flex items-center justify-center border border-black/10"
            style={{ width: size, height: size }}>
      {isImage(a.content_type) ? (url && !broken && !failed
        ? <img src={url} alt="" onError={() => setBroken(true)} className="w-full h-full object-cover" />
        : <span className="flex flex-col items-center text-[10px] text-ink-soft"><ImageOff size={18} className="text-ink/30" />{broken ? 'HEIC' : ''}</span>)
        : isVideo(a.content_type) ? (
          <span className="flex flex-col items-center text-ink-soft text-[10px]">
            <span className="w-9 h-9 rounded-full bg-black/60 text-white flex items-center justify-center"><Play size={16} /></span>
            video
          </span>
        ) : <FileText size={22} className="text-ink/40" />}
    </button>
    {onDelete && (
      <button type="button" title="O'chirish" onClick={() => onDelete(a)}
              className="absolute -top-1.5 -right-1.5 bg-danger text-white rounded-full p-0.5 shadow">
        <X size={12} />
      </button>
    )}
    </div>
  );
}

/** Full-screen viewer for a photo or a video. */
export function MediaViewer({ a, onClose }: { a: AttachmentOut; onClose: () => void }) {
  // Videos / PDFs are not cached: released as soon as the viewer closes
  const { url, failed } = useBlobUrl(`/ombor/attachments/${a.id}`, isImage(a.content_type));
  const [broken, setBroken] = useState(false);
  useLayer(onClose);
  return (
    <div className="fixed inset-0 z-[80] bg-black/90 flex flex-col" onClick={onClose}>
      <div className="flex items-center justify-between p-3 text-white text-sm">
        <span className="truncate">{a.filename} · {a.uploaded_by_name}</span>
        <button className="p-2" onClick={onClose}><X size={22} /></button>
      </div>
      <div className="flex-1 flex items-center justify-center p-2" onClick={(e) => e.stopPropagation()}>
        {failed ? <span className="text-white/80">Faylni yuklab bo'lmadi</span>
          : !url ? <span className="text-white/70">Yuklanmoqda... ({Math.round(a.size_bytes / 1024 / 1024 * 10) / 10} MB)</span>
          : broken ? (
            <div className="text-center text-white/80 space-y-3">
              <p>Bu brauzer bu formatni ko'rsata olmaydi ({a.content_type}).</p>
              <a href={url} download={a.filename} className="btn-primary">Yuklab olish</a>
            </div>
          )
          : isVideo(a.content_type) ? <video src={url} controls autoPlay playsInline onError={() => setBroken(true)} className="max-h-full max-w-full" />
          : isImage(a.content_type) ? <img src={url} alt="" onError={() => setBroken(true)} className="max-h-full max-w-full object-contain" />
          : <a href={url} target="_blank" rel="noopener" className="btn-primary">Faylni ochish</a>}
      </div>
    </div>
  );
}

/** Local (not yet uploaded) file preview. */
/** Object URL for a local File, created and revoked inside one effect (StrictMode-safe). */
function useFileUrl(file: File | null, enabled = true): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!file || !enabled) { setUrl(null); return; }
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file, enabled]);
  return url;
}

export function LocalTile({ file, onRemove, size = 72 }: { file: File; onRemove?: () => void; size?: number }) {
  const url = useFileUrl(file, isImage(file.type));
  return (
    <div className="relative shrink-0 rounded-button overflow-hidden bg-black/5 border border-black/10 flex items-center justify-center"
         style={{ width: size, height: size }}>
      {url ? <img src={url} alt="" className="w-full h-full object-cover" />
        : isVideo(file.type) ? <span className="text-[10px] text-ink-soft flex flex-col items-center"><Play size={18} />video</span>
        : <FileText size={20} className="text-ink/40" />}
      {onRemove && (
        <button type="button" onClick={onRemove} className="absolute top-0.5 right-0.5 bg-black/60 text-white rounded-full p-0.5">
          <X size={12} />
        </button>
      )}
    </div>
  );
}

/**
 * Product picker — a searchable list WITH PHOTOS (full screen on phones).
 * `onCreate` adds a "Yangi mahsulot" button (catalog item created on the spot).
 */
export function ProductPicker({ products, onPick, onClose, onCreate, hideStock }: {
  products: StockRow[];
  onPick: (p: StockRow) => void;
  onClose: () => void;
  onCreate?: () => void;
  hideStock?: boolean;
}) {
  const [q, setQ] = useState('');
  const [sup, setSup] = useState('');
  const suppliers = useMemo(() => {
    const m = new Map<string, string>();
    for (const p of products) m.set(p.supplier_id, p.supplier_name ?? '—');
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [products]);
  const list = useMemo(() => {
    const s = q.trim().toLowerCase();
    return products.filter((p) => (!sup || p.supplier_id === sup)
      && (!s || p.name.toLowerCase().includes(s) || (p.supplier_name ?? '').toLowerCase().includes(s)));
  }, [products, q, sup]);
  return (
    <Sheet title="Mahsulotni tanlang" icon={<Package size={18} />} onClose={onClose}>
      <div className="sticky -top-4 z-[1] bg-card pb-2 space-y-2">
        <div className="flex items-center gap-2 bg-white border border-black/10 rounded-button px-3 py-2.5">
          <Search size={18} className="text-ink/40" />
          <input autoFocus={!('ontouchstart' in window)} placeholder="Nomi bo'yicha qidirish..." value={q}
                 onChange={(e) => setQ(e.target.value)} className="bg-transparent outline-none flex-1 min-w-0" />
        </div>
        {suppliers.length > 1 && (
          <Select value={sup} onChange={setSup} allowEmpty emptyLabel="Barcha yetkazib beruvchilar"
                  placeholder="Barcha yetkazib beruvchilar" searchable
                  options={suppliers.map(([id, name]) => ({ value: id, label: name }))} />
        )}
        {onCreate && (
          <button type="button" onClick={onCreate} className="btn-ghost border border-dashed border-primary/40 text-primary w-full">
            <Plus size={16} /> Ro'yxatda yo'q — yangi mahsulot qo'shish
          </button>
        )}
      </div>
      {list.length === 0 ? <div className="text-sm text-ink-soft text-center py-8">Topilmadi</div> : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {list.map((p) => (
            <button key={p.product_id} type="button" onClick={() => onPick(p)}
                    className="flex items-center gap-3 rounded-button border border-black/10 p-2 text-left hover:bg-black/[0.03] active:bg-black/5">
              <ProductThumb id={p.product_id} v={p.photo_v} size={56} />
              <div className="min-w-0 flex-1">
                <div className="font-medium leading-tight line-clamp-2">{p.name}</div>
                <div className="text-xs text-ink-soft truncate">{p.supplier_name}</div>
                {!hideStock && <div className="text-xs mt-0.5">Omborda: <b>{formatQty(p.qty, p.unit)}</b></div>}
              </div>
            </button>
          ))}
        </div>
      )}
    </Sheet>
  );
}

/** Field button that shows the chosen product with its photo. */
export function PickedProduct({ p, placeholder = 'Mahsulotni tanlang', onClick, invalid, readOnly }: {
  p?: StockRow | null; placeholder?: string; onClick?: () => void; invalid?: boolean; readOnly?: boolean;
}) {
  return (
    <button type="button" onClick={onClick} disabled={readOnly}
            className={cn('w-full flex items-center gap-3 rounded-button border p-2 text-left bg-white',
              invalid ? 'border-danger' : 'border-black/10', !readOnly && 'hover:bg-black/[0.02]')}>
      {p ? <ProductThumb id={p.product_id} v={p.photo_v} size={52} /> : (
        <div className="w-[52px] h-[52px] rounded-button bg-black/5 flex items-center justify-center shrink-0"><Package size={22} className="text-ink/25" /></div>
      )}
      <div className="min-w-0 flex-1">
        <div className={cn('font-medium leading-tight line-clamp-2', !p && 'text-ink-soft font-normal')}>{p ? p.name : placeholder}</div>
        {p && <div className="text-xs text-ink-soft truncate">{p.supplier_name} · omborda {formatQty(p.qty, p.unit)}</div>}
      </div>
      {p && !readOnly && <Check size={16} className="text-success shrink-0" />}
    </button>
  );
}

/** Create a catalog item right while receiving (name, unit, price, photo). */
export function NewProductSheet({ supplierId, suppliers, onClose, onCreated }: {
  supplierId?: string; suppliers?: LookupItem[]; onClose: () => void; onCreated: (p: StockRow) => void;
}) {
  const [sup, setSup] = useState(supplierId ?? '');
  const [name, setName] = useState('');
  const [unit, setUnit] = useState('dona');
  const [price, setPrice] = useState('');
  const [currency, setCurrency] = useState<'UZS' | 'USD'>('UZS');
  const [photo, setPhoto] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const cam = useRef<HTMLInputElement>(null);

  async function save() {
    if (!sup) return toast.error('Yetkazib beruvchini tanlang');
    if (name.trim().length < 2) return toast.error('Nomini yozing');
    setBusy(true);
    try {
      const { data } = await api.post<StockRow>('/ombor/products', {
        supplier_id: sup, name: name.trim(), unit, currency,
        unit_price: Number(price.replace(/\s/g, '').replace(',', '.')) || 0,
      });
      let row = data;
      const [small] = photo ? await prepareFiles([photo]) : [];
      if (small) {
        const fd = new FormData();
        fd.append('file', small);
        try {
          await api.put(`/ombor/products/${data.product_id}/photo`, fd, { headers: { 'Content-Type': 'multipart/form-data' } });
          row = { ...data, photo_v: String(Date.now()) };
        } catch { toast.error('Rasm yuklanmadi'); }
      }
      toast.success(`«${data.name}» qo'shildi`);
      onCreated(row);
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet title="Yangi mahsulot" icon={<Plus size={18} />} onClose={onClose} busy={busy}
           dirty={!!name.trim() || !!photo}
           footer={(<>
             <button className="btn-ghost" onClick={onClose}>Bekor qilish</button>
             <button className="btn-primary flex-1 sm:flex-none" disabled={busy} onClick={save}>Qo'shish</button>
           </>)}>
      <div className="flex gap-3 items-start">
        <button type="button" onClick={() => cam.current?.click()}
                className="w-24 h-24 shrink-0 rounded-button border-2 border-dashed border-black/15 flex flex-col items-center justify-center text-xs text-ink-soft overflow-hidden">
          {photo ? <LocalPreview file={photo} /> : (<><Camera size={24} className="mb-1" />Rasm</>)}
        </button>
        <input ref={cam} type="file" accept="image/*" capture="environment" className="hidden"
               onChange={(e) => { setPhoto(e.target.files?.[0] ?? null); e.target.value = ''; }} />
        <div className="flex-1 space-y-3">
          <Field label="Nomi">
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Masalan: Termostat TR-90" />
          </Field>
        </div>
      </div>
      {!supplierId && suppliers && (
        <Field label="Yetkazib beruvchi">
          <Select value={sup} onChange={setSup} options={suppliers.map((s) => ({ value: s.id, label: `${s.label} (${s.hint})` }))} placeholder="Tanlang" />
        </Field>
      )}
      <Field label="O'lchov birligi">
        <div className="flex flex-wrap gap-1.5">
          {UNITS.map((u) => (
            <button key={u} type="button" onClick={() => setUnit(u)}
                    className={cn('rounded-full border px-3 py-1.5 text-sm', unit === u ? 'border-primary bg-primary text-white' : 'border-black/10')}>
              {u}
            </button>
          ))}
        </div>
      </Field>
      <div className="grid grid-cols-[1fr_auto] gap-2">
        <Field label={`Narxi (1 ${unit})`}>
          <input className="input" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value.replace(/[^\d.,\s]/g, ''))} placeholder="0" />
        </Field>
        <Field label="Valyuta">
          <div className="flex gap-1">
            {(['UZS', 'USD'] as const).map((c) => (
              <button key={c} type="button" onClick={() => setCurrency(c)}
                      className={cn('rounded-button border px-3 h-10 text-sm', currency === c ? 'border-primary bg-primary text-white' : 'border-black/10')}>{c === 'UZS' ? "so'm" : '$'}</button>
            ))}
          </div>
        </Field>
      </div>
    </Sheet>
  );
}

function LocalPreview({ file }: { file: File }) {
  const url = useFileUrl(file);
  return url ? <img src={url} alt="" className="w-full h-full object-cover" /> : null;
}
