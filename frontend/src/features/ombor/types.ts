// Kirim-chiqim (ombor nazorati) — API types and shared labels. See docs/SPEC.md.
import { api } from '@/api/client';
import { formatMoney } from '@/lib/format';

export type StockStatus = 'none' | 'ok' | 'low' | 'out';
export type DocType = 'receipt' | 'issue' | 'count';
export type ReceiptSource = 'supplier' | 'return' | 'other';
export type IssuePurpose = 'production' | 'service' | 'order' | 'other';

export interface CurrencyAmount { currency: string; amount: number }

export interface StockRow {
  product_id: string;
  name: string;
  unit: string;
  scope: 'ichki' | 'tashqi';
  supplier_id: string;
  supplier_name?: string | null;
  qty: number;
  min_qty: number;
  unit_price: number;
  currency: string;
  value: number;
  status: StockStatus;
  moves: number;
  last_move_at?: string | null;
  archived: boolean;
  photo_v?: string | null;
}

export interface OmborSummary {
  live: boolean;
  started_at?: string | null;
  products: number;
  low: number;
  out: number;
  stock_value: CurrencyAmount[];
  pending_loads: number;
  pending_old: number;
  pending_enabled: boolean;
  receipts_today: number;
  issues_today: number;
  draft_counts: number;
}

export interface PendingLine {
  taminot_tx_id: string;
  product_id: string;
  product_name: string;
  unit: string;
  qty: number;
  unit_price: number;
  currency: string;
  note?: string | null;
}

export interface PendingLoad {
  key: string;
  supplier_id: string;
  supplier_name: string;
  scope: string;
  created_at: string;
  created_by_name?: string | null;
  lines: PendingLine[];
}

export interface AttachmentOut {
  id: string;
  line_id?: string | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
  uploaded_by_name?: string | null;
}

export interface DocLine {
  id: string;
  product_id: string;
  product_name: string;
  unit: string;
  qty: number;
  expected_qty?: number | null;
  diff?: number | null;
  unit_price: number;
  currency: string;
  value: number;
  taminot_tx_id?: string | null;
  note?: string | null;
  weight_kg?: number | null;
  photo_v?: string | null;
  attachments?: AttachmentOut[];
}

export interface Doc {
  id: string;
  doc_type: DocType;
  number: number;
  code: string;
  doc_date: string;
  status: 'confirmed' | 'cancelled' | 'draft';
  source?: ReceiptSource | null;
  purpose?: IssuePurpose | null;
  scope?: string | null;
  supplier_id?: string | null;
  supplier_name?: string | null;
  employee_id?: string | null;
  employee_name?: string | null;
  delivered_by?: string | null;
  service_ticket_id?: string | null;
  service_ticket_code?: string | null;
  order_id?: string | null;
  order_code?: string | null;
  note?: string | null;
  line_count: number;
  totals: CurrencyAmount[];
  shortage: CurrencyAmount[];
  has_discrepancy: boolean;
  attachment_count: number;
  created_at: string;
  created_by_id?: string | null;
  created_by_name?: string | null;
  confirmed_at?: string | null;
  confirmed_by_name?: string | null;
  cancelled_at?: string | null;
  cancelled_by_name?: string | null;
  cancel_reason?: string | null;
  lines?: DocLine[] | null;
  attachments?: AttachmentOut[] | null;
}

export interface Movement {
  id: string;
  created_at: string;
  occurred_on: string;
  product_id: string;
  product_name: string;
  unit: string;
  qty: number;
  balance?: number | null;
  kind: 'opening' | 'receipt' | 'issue' | 'count' | 'cancel';
  doc_type: string;
  doc_id?: string | null;
  doc_code?: string | null;
  unit_price: number;
  currency: string;
  value: number;
  employee_name?: string | null;
  created_by_name?: string | null;
}

export interface LookupItem { id: string; label: string; hint?: string | null }

export const SOURCE_LABEL: Record<ReceiptSource, string> = {
  supplier: 'Yetkazib beruvchidan',
  return: 'Xodim qaytardi',
  other: 'Boshqa',
};

export const PURPOSE_LABEL: Record<IssuePurpose, string> = {
  production: 'Ishlab chiqarish',
  service: 'Servis',
  order: 'Buyurtma',
  other: 'Boshqa',
};

export const KIND_LABEL: Record<Movement['kind'], string> = {
  opening: "Boshlang'ich qoldiq",
  receipt: 'Kirim',
  issue: 'Chiqim',
  count: 'Inventarizatsiya',
  cancel: 'Storno',
};

export const STATUS_META: Record<StockStatus, { label: string; cls: string }> = {
  ok: { label: 'Yetarli', cls: 'bg-success/15 text-success' },
  low: { label: 'Kam qoldi', cls: 'bg-warning/15 text-warning' },
  out: { label: 'Tugagan', cls: 'bg-danger/15 text-danger' },
  none: { label: "Harakat yo'q", cls: 'bg-black/5 text-ink-soft' },
};

export const DOC_STATUS_META: Record<Doc['status'], { label: string; cls: string }> = {
  confirmed: { label: 'Tasdiqlangan', cls: 'bg-success/15 text-success' },
  cancelled: { label: 'Storno', cls: 'bg-danger/15 text-danger' },
  draft: { label: 'Qoralama', cls: 'bg-warning/15 text-warning' },
};

export function fmtTotals(list: CurrencyAmount[] | undefined | null): string {
  if (!list || list.length === 0) return '—';
  return list.map((t) => formatMoney(t.amount, t.currency)).join(' · ');
}

export function errMsg(e: any): string {
  const d = e?.response?.data?.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) return d.map((x) => x?.msg).filter(Boolean).join('; ') || 'Xatolik yuz berdi';
  return 'Xatolik yuz berdi';
}

const pad2 = (n: number) => String(n).padStart(2, '0');
export const isoDate = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
export function daysAgo(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return isoDate(d);
}

/** Decimal input → number (accepts "," and spaces); NaN when invalid. */
export function parseQty(raw: string): number {
  const s = raw.replace(/\s/g, '').replace(',', '.');
  if (!s) return NaN;
  return Number(s);
}

/** Opens a JWT-protected attachment in a new tab. */
export async function openAttachment(id: string): Promise<void> {
  const res = await api.get(`/ombor/attachments/${id}`, { responseType: 'blob' });
  const url = URL.createObjectURL(res.data);
  window.open(url, '_blank', 'noopener');
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export interface UploadJob { file: File; lineId?: string | null }

/** Uploads one by one; `onProgress(0..100)` covers all bytes. Returns failed count. */
export async function uploadAttachments(
  docType: DocType, id: string, jobs: (File | UploadJob)[], onProgress?: (pct: number) => void,
): Promise<number> {
  const list = jobs.map((j) => (j instanceof File ? { file: j } : j));
  const total = list.reduce((a, j) => a + j.file.size, 0) || 1;
  let done = 0;
  let failed = 0;
  for (const j of list) {
    const fd = new FormData();
    fd.append('file', j.file);
    if (j.lineId) fd.append('line_id', j.lineId);
    try {
      await api.post(`/ombor/${docType}/${id}/attachments`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 0,
        onUploadProgress: (e) => onProgress?.(Math.round(((done + (e.loaded ?? 0)) / total) * 100)),
      });
    } catch {
      failed += 1;
    }
    done += j.file.size;
    onProgress?.(Math.round((done / total) * 100));
  }
  return failed;
}

export const ATTACH_ACCEPT = 'image/*,video/*,application/pdf';
export const isVideo = (t: string) => t.startsWith('video/');
export const isImage = (t: string) => t.startsWith('image/');
export const UNITS = ['dona', 'kg', 'metr', 'list', 'litr', 'm²', 'komplekt', 'rulon', 'qop'];

// ---------------------------------------------------------------------------
// Aylanma (oborotka)
export interface TurnoverRow {
  product_id: string;
  name: string;
  unit: string;
  scope: string;
  supplier_name?: string | null;
  currency: string;
  unit_price: number;
  opening: number;
  receipt: number;
  issue: number;
  adjust: number;
  closing: number;
  receipt_value: number;
  issue_value: number;
  adjust_value: number;
  closing_value: number;
}

export interface TurnoverReport {
  date_from: string;
  date_to: string;
  rows: TurnoverRow[];
  receipt_total: CurrencyAmount[];
  issue_total: CurrencyAmount[];
  adjust_total: CurrencyAmount[];
  closing_total: CurrencyAmount[];
}

// ---------------------------------------------------------------------------
// Dates
export const MONTHS = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust',
  'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr'];
const MONTHS_GEN = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust',
  'sentabr', 'oktabr', 'noyabr', 'dekabr'];
const WEEKDAYS = ['yakshanba', 'dushanba', 'seshanba', 'chorshanba', 'payshanba', 'juma', 'shanba'];

/** "2026-12-01" → Date at local midnight (no UTC shift). */
export function parseIso(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d);
}

export function addDays(iso: string, n: number): string {
  const d = parseIso(iso);
  d.setDate(d.getDate() + n);
  return isoDate(d);
}

/** "1-dekabr, seshanba" (+ year when not the current one). */
export function dayTitle(iso: string): string {
  const d = parseIso(iso);
  const y = d.getFullYear() !== new Date().getFullYear() ? ` ${d.getFullYear()}` : '';
  return `${d.getDate()}-${MONTHS_GEN[d.getMonth()]}${y}, ${WEEKDAYS[d.getDay()]}`;
}

export function dayBadge(iso: string): string | null {
  const today = isoDate(new Date());
  if (iso === today) return 'Bugun';
  if (iso === addDays(today, -1)) return 'Kecha';
  return null;
}

/** month 1–12, or 0 = whole year → [from, to]. */
export function monthRange(year: number, month: number): [string, string] {
  if (month === 0) return [`${year}-01-01`, `${year}-12-31`];
  const last = new Date(year, month, 0).getDate();
  const mm = String(month).padStart(2, '0');
  return [`${year}-${mm}-01`, `${year}-${mm}-${String(last).padStart(2, '0')}`];
}

export function sumTotals(lists: CurrencyAmount[][]): CurrencyAmount[] {
  const acc: Record<string, number> = {};
  for (const l of lists) for (const t of l) acc[t.currency] = (acc[t.currency] ?? 0) + t.amount;
  return Object.entries(acc).filter(([, v]) => v).map(([currency, amount]) => ({ currency, amount }));
}

/** UUID v4 that also works on plain-http LAN addresses (crypto.randomUUID needs HTTPS). */
export function newUuid(): string {
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/** Network error/timeout: the server may have saved it — the form can be re-sent safely. */
export const isNetworkError = (e: any) => !e?.response;
