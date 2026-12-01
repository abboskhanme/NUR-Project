import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { FileText, Paperclip, Undo2 } from 'lucide-react';

import { api } from '@/api/client';
import { cn } from '@/lib/cn';
import { formatDate, formatDateTime, formatMoney, formatQty } from '@/lib/format';
import { usePermissions } from '@/lib/permissions';
import { AttachPicker, Sheet, Skeleton } from './ui';
import { MediaTile, MediaViewer, ProductThumb } from './media';
import {
  DOC_STATUS_META, PURPOSE_LABEL, SOURCE_LABEL, errMsg, fmtTotals,
  uploadAttachments, type AttachmentOut, type Doc, type DocType,
} from './types';

const PATH: Record<DocType, string> = { receipt: 'receipts', issue: 'issues', count: 'counts' };
const TITLE: Record<DocType, string> = { receipt: 'Kirim', issue: 'Chiqim', count: 'Inventarizatsiya' };

/** Read-only view of a confirmed/cancelled document; storno for approvers. */
export default function DocDetailModal({ docType, id, onClose }: {
  docType: DocType;
  id: string;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const { can } = usePermissions();
  const canApprove = can('ombor:approve');
  const { user, isSuperadmin } = usePermissions();
  // Whoever entered the document cannot undo it or remove its evidence (backend enforces too)
  const ownDoc = (d?: Doc) => !!d && !!user && d.created_by_id === user.id && !isSuperadmin;
  const canWrite = can('ombor:write');
  const [reason, setReason] = useState('');
  const [storno, setStorno] = useState(false);
  const [busy, setBusy] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [viewing, setViewing] = useState<AttachmentOut | null>(null);

  const { data: doc, isLoading } = useQuery<Doc>({
    queryKey: ['ombor', 'doc', docType, id],
    queryFn: () => api.get(`/ombor/${PATH[docType]}/${id}`).then((r) => r.data),
  });

  const refresh = () => qc.invalidateQueries({ queryKey: ['ombor'] });

  async function doStorno() {
    if (reason.trim().length < 3) return toast.error('Sababini yozing');
    setBusy(true);
    try {
      await api.post(`/ombor/${PATH[docType]}/${id}/cancel`, { reason: reason.trim() });
      toast.success('Storno qilindi');
      refresh();
      setStorno(false);
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  async function removeAtt(a: AttachmentOut) {
    if (!window.confirm(`«${a.filename}» o'chirilsinmi? Bu dalil fayli.`)) return;
    try {
      await api.delete(`/ombor/attachments/${a.id}`);
      toast.success("O'chirildi");
      refresh();
    } catch (e) {
      toast.error(errMsg(e));
    }
  }

  async function addFiles() {
    setBusy(true);
    const failed = await uploadAttachments(docType, id, files);
    setBusy(false);
    if (failed) toast.error(`${failed} ta fayl yuklanmadi`);
    else toast.success('Fayl qo\'shildi');
    setFiles([]);
    refresh();
  }

  const isCount = docType === 'count';

  return (
    <Sheet title={doc ? `${TITLE[docType]} ${doc.code}` : TITLE[docType]} icon={<FileText size={18} />}
           onClose={onClose} wide
           footer={doc && doc.status === 'confirmed' && canApprove && !ownDoc(doc) && !storno ? (
             <button className="btn-ghost text-danger border border-danger/30" onClick={() => setStorno(true)}>
               <Undo2 size={16} /> Storno
             </button>
           ) : undefined}>
      {isLoading || !doc ? <Skeleton rows={4} /> : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className={cn('badge', DOC_STATUS_META[doc.status].cls)}>{DOC_STATUS_META[doc.status].label}</span>
            {doc.has_discrepancy && <span className="badge bg-warning/15 text-warning">Farq bor</span>}
            <span className="text-sm text-ink-soft">{formatDate(doc.doc_date)}</span>
          </div>

          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2 text-sm">
            {doc.source && <Info k="Turi" v={SOURCE_LABEL[doc.source]} />}
            {doc.purpose && <Info k="Maqsad" v={PURPOSE_LABEL[doc.purpose]} />}
            {doc.supplier_name && <Info k="Yetkazib beruvchi" v={doc.supplier_name} />}
            {doc.employee_name && (
              <Info k={docType === 'issue' ? 'Kimga berildi' : isCount ? "Mas'ul" : 'Kim qaytardi'} v={doc.employee_name} />
            )}
            {doc.delivered_by && <Info k="Olib keldi" v={doc.delivered_by} />}
            {doc.service_ticket_code && <Info k="Servis arizasi" v={doc.service_ticket_code} />}
            {doc.order_code && <Info k="Buyurtma" v={doc.order_code} />}
            <Info k="Kiritdi" v={`${doc.created_by_name || '—'} · ${formatDateTime(doc.created_at)}`} />
            {doc.confirmed_at && <Info k="Tasdiqladi" v={`${doc.confirmed_by_name || '—'} · ${formatDateTime(doc.confirmed_at)}`} />}
            {doc.note && <Info k="Izoh" v={doc.note} />}
            <Info k={isCount ? 'Farq qiymati' : 'Jami'} v={fmtTotals(doc.totals)} />
            {isCount && doc.shortage.length > 0 && <Info k="Kamomad" v={<span className="text-danger font-semibold">{fmtTotals(doc.shortage)}</span>} />}
          </dl>

          {doc.status === 'cancelled' && (
            <div className="rounded-button bg-danger/10 text-danger px-3 py-2 text-sm">
              <b>Storno</b>: {doc.cancel_reason} — {doc.cancelled_by_name}, {formatDateTime(doc.cancelled_at)}
            </div>
          )}

          {/* Lines — one card per product with its photo and evidence */}
          <div className="space-y-2">
            {(doc.lines ?? []).map((l, i) => (
              <div key={l.id} className={cn('rounded-card border p-3',
                l.diff && l.diff < 0 ? 'border-danger/40' : l.diff ? 'border-warning/50' : 'border-black/10')}>
                <div className="flex gap-3">
                  <ProductThumb id={l.product_id} v={l.photo_v} size={56} />
                  <div className="flex-1 min-w-0">
                    <div className="font-medium leading-tight">{i + 1}. {l.product_name}</div>
                    <div className="flex flex-wrap gap-x-4 gap-y-0.5 mt-1 text-sm">
                      {l.expected_qty != null && <span className="text-ink-soft">{isCount ? 'Tizimda' : 'Kutilgan'}: {formatQty(l.expected_qty, l.unit)}</span>}
                      <span><b>{isCount ? 'Sanaldi' : 'Soni'}: {formatQty(l.qty, l.unit)}</b></span>
                      {l.weight_kg != null && <span>Og'irligi: <b>{formatQty(l.weight_kg)} kg</b></span>}
                      {!!l.diff && <span className={l.diff < 0 ? 'text-danger font-semibold' : 'text-warning font-semibold'}>Farq: {l.diff > 0 ? '+' : ''}{formatQty(l.diff)}</span>}
                    </div>
                    <div className="text-xs text-ink-soft mt-0.5">
                      {formatMoney(l.unit_price, l.currency)}/{l.unit} · {formatMoney(l.value, l.currency)}
                      {l.note ? ` · ${l.note}` : ''}
                    </div>
                  </div>
                </div>
                {(l.attachments?.length ?? 0) > 0 && (
                  <div className="flex flex-wrap gap-2 mt-2">
                    {l.attachments!.map((a) => <MediaTile key={a.id} a={a} size={72} onOpen={setViewing} onDelete={canApprove && !ownDoc(doc) ? removeAtt : undefined} />)}
                  </div>
                )}
              </div>
            ))}
          </div>

          <div>
            <div className="text-sm font-semibold mb-2 flex items-center gap-1.5">
              <Paperclip size={14} /> Umumiy rasm / video / nakladnoy ({doc.attachments?.length ?? 0})
            </div>
            <div className="flex flex-wrap gap-2">
              {(doc.attachments ?? []).map((a) => <MediaTile key={a.id} a={a} onOpen={setViewing} onDelete={canApprove && !ownDoc(doc) && a.uploaded_by_name !== user?.full_name ? removeAtt : undefined} />)}
            </div>
            {canWrite && doc.status !== 'cancelled' && (
              <div className="mt-2 space-y-2">
                <AttachPicker files={files} onChange={setFiles} />
                {files.length > 0 && (
                  <button className="btn-primary" disabled={busy} onClick={addFiles}>Yuklash</button>
                )}
              </div>
            )}
          </div>

          {storno && (
            <div className="rounded-button border border-danger/30 bg-danger/5 p-3 space-y-2">
              <div className="text-sm font-semibold text-danger">Storno — hujjat bekor qilinadi, qoldiq qaytariladi</div>
              <p className="text-xs text-ink-soft">
                Hujjat o'chirilmaydi: tarixda «Storno» belgisi bilan qoladi, sababi va kim qilgani yoziladi.
                Rahbarga Telegram orqali xabar boradi.
              </p>
              <textarea className="input" rows={2} placeholder="Sabab (majburiy)" value={reason}
                        onChange={(e) => setReason(e.target.value)} />
              <div className="flex gap-2 justify-end">
                <button className="btn-ghost" onClick={() => setStorno(false)}>Orqaga</button>
                <button className="btn-danger" disabled={busy} onClick={doStorno}>Storno qilish</button>
              </div>
            </div>
          )}
        </>
      )}
      {viewing && <MediaViewer a={viewing} onClose={() => setViewing(null)} />}
    </Sheet>
  );
}

function Info({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex sm:block justify-between gap-3">
      <dt className="text-ink-soft text-xs">{k}</dt>
      <dd className="text-right sm:text-left">{v}</dd>
    </div>
  );
}
