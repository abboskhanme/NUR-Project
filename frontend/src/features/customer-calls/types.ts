// Mijozlar bilan bog'lanish — shared types and Uzbek labels.

export type CallStatus = 'not_called' | 'called' | 'no_answer' | 'callback';
export type CallSource = 'instagram' | 'youtube' | 'telegram' | 'referral' | 'other' | 'unknown';
export type CoalPeriod = 'day' | 'month';

export interface CallRow {
  key: string;
  order_id: string;
  unit_no: number;
  units_in_order: number;
  order_code: string;
  order_date: string;
  delivered_at?: string | null;
  order_status: string;
  customer_id: string;
  customer_name: string;
  phone?: string | null;
  phone2?: string | null;
  region?: string | null;
  address?: string | null;
  product_name: string;
  bunker_direction?: string | null;
  unit_uid?: string | null;
  status: CallStatus;
  source?: CallSource | null;
  rating?: number | null;
  coal_amount?: string | number | null;
  coal_period?: CoalPeriod | null;
  coal_note?: string | null;
  note?: string | null;
  called_by_name?: string | null;
  called_at?: string | null;
}

export interface CallSummary {
  total: number;
  called: number;
  not_called: number;
  no_answer: number;
  callback: number;
  rated: number;
  avg_rating: number | null;
  sources: { key: CallSource; count: number }[];
  coal_reported: number;
  avg_coal_per_day: number | null;
  avg_coal_per_month: number | null;
}

export interface CallList {
  date_from: string;
  date_to: string;
  items: CallRow[];
  summary: CallSummary;
}

export const STATUS_LABEL: Record<CallStatus, string> = {
  not_called: "Qo'ng'iroq qilinmagan",
  called: 'Qilindi',
  no_answer: "Ko'tarmadi",
  callback: "Qayta qo'ng'iroq",
};

export const STATUS_CLASS: Record<CallStatus, string> = {
  not_called: 'bg-black/5 text-ink/70',
  called: 'bg-emerald-100 text-emerald-700',
  no_answer: 'bg-rose-100 text-rose-700',
  callback: 'bg-amber-100 text-amber-700',
};

export const STATUSES: CallStatus[] = ['not_called', 'called', 'no_answer', 'callback'];

export const SOURCE_LABEL: Record<CallSource, string> = {
  instagram: 'Instagram',
  youtube: 'YouTube',
  telegram: 'Telegram',
  referral: 'Tanish-tavsiya',
  other: 'Boshqa',
  unknown: "Esida yo'q",
};

export const SOURCES: CallSource[] = ['instagram', 'youtube', 'telegram', 'referral', 'other', 'unknown'];

export const SOURCE_BAR: Record<CallSource, string> = {
  instagram: 'bg-pink-500',
  youtube: 'bg-red-500',
  telegram: 'bg-sky-500',
  referral: 'bg-emerald-500',
  other: 'bg-violet-500',
  unknown: 'bg-slate-400',
};

export const PERIOD_LABEL: Record<CoalPeriod, string> = {
  day: 'sutkasiga',
  month: 'oyiga',
};

export const DIRECTION_LABEL: Record<string, string> = { right: "O'ng", left: 'Chap' };

/** "12.5" → "12,5" — trims trailing zeros of a decimal string. */
export function fmtNum(v: string | number | null | undefined, digits = 1): string {
  if (v == null || v === '') return '—';
  const n = Number(v);
  if (Number.isNaN(n)) return '—';
  return n.toLocaleString('ru-RU', { maximumFractionDigits: digits }).replace(/ /g, ' ');
}
