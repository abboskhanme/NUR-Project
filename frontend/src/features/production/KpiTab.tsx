import { Fragment, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { Archive, ArchiveRestore, CalendarDays, Factory, Pencil, Plus, X } from 'lucide-react';

import { api } from '@/api/client';
import Card from '@/components/ui/Card';
import EmptyState from '@/components/ui/EmptyState';
import ConfirmModal from '@/components/ui/ConfirmModal';
import MoneyInput from '@/components/ui/MoneyInput';
import { formatDate } from '@/lib/format';
import { usePermissions } from '@/lib/permissions';

// Ishbay / KPI — ishchilar kunlik qilgan ishlari va ularning summasi.
// Alohida hisob: HR oylikka ta'sir qilmaydi.

type Dept = 'assembly' | 'production' | 'office';
type View = 'day' | 'month' | 'rates';

interface KpiEmployee { id: string; full_name: string; department_type: Dept }
interface PieceRate {
  id: string; name: string; product_label: string | null; department_type: Dept;
  price: string; status: 'active' | 'archived'; updated_at: string;
}
interface PieceWork {
  id: string; work_date: string; employee_id: string; employee_name: string;
  department_type: Dept; rate_id: string; rate_name: string; quantity: number;
  unit_price: string; amount: string; unit_code: string | null; created_by_name: string | null;
}
interface KpiRow {
  employee_id: string; full_name: string; department_type: Dept; work_days: number;
  quantity: number; amount: string;
  items: { rate_id: string; rate_name: string; quantity: number; amount: string }[];
}
interface KpiSummary { employees: KpiRow[]; total_quantity: number; total_amount: string }

const DEPT_LABEL: Record<Dept, string> = {
  assembly: "Yig'uv boʻlimi", production: 'Ishlab chiqarish', office: 'Ofis xodimlari',
};
// HR sahifasidagi bo'lim ranglari bilan bir xil
const DEPT_DOT: Record<Dept, string> = {
  assembly: 'bg-blue-500', production: 'bg-green-600', office: 'bg-red-500',
};
const DEPT_HEAD: Record<Dept, string> = {
  assembly: 'bg-blue-50 text-blue-600', production: 'bg-green-50 text-green-700', office: 'bg-red-50 text-red-600',
};
// Ishbayga eng yaqin bo'lim birinchi
const DEPT_ORDER: Dept[] = ['assembly', 'production', 'office'];
const deptOf = (d: string | null | undefined): Dept =>
  d === 'assembly' || d === 'office' ? d : 'production';

/** Ro'yxatni bo'limlar bo'yicha guruhlaydi (DEPT_ORDER tartibida, bo'shlari tashlanadi). */
function groupByDept<T>(list: T[], dept: (x: T) => string | null | undefined): [Dept, T[]][] {
  return DEPT_ORDER
    .map((d) => [d, list.filter((x) => deptOf(dept(x)) === d)] as [Dept, T[]])
    .filter(([, items]) => items.length > 0);
}

function GroupHead({ dept, colSpan, children }: { dept: Dept; colSpan: number; children?: React.ReactNode }) {
  return (
    <tr className={DEPT_HEAD[dept]}>
      <td colSpan={colSpan} className="py-1.5 pr-3 text-xs font-semibold">
        <span className="inline-flex items-center gap-2">
          <span className={`w-2 h-2 rounded-full ${DEPT_DOT[dept]}`} />
          {DEPT_LABEL[dept]}
          {children && <span className="text-ink font-normal">{children}</span>}
        </span>
      </td>
    </tr>
  );
}
const MONTHS = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun',
  'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr'];
const TONES = {
  primary: 'border-primary/20 bg-primary/5 text-primary',
  success: 'border-success/25 bg-success/10 text-success',
  warning: 'border-warning/25 bg-warning/10 text-warning',
  accent: 'border-accent/25 bg-accent/10 text-accent',
};

const pad2 = (n: number) => String(n).padStart(2, '0');
const isoDate = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
const num = (v: number | string) =>
  Math.round(Number(v) || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ' ');

function Stat({ label, value, tone }: { label: string; value: string | number; tone: keyof typeof TONES }) {
  return (
    <div className={`rounded-button border p-2.5 ${TONES[tone]}`}>
      <div className="text-xs font-medium opacity-80">{label}</div>
      <div className="text-xl font-bold tabular-nums truncate">{value}</div>
    </div>
  );
}

function EmpName({ name, dept }: { name: string; dept: Dept }) {
  return (
    <div className="flex items-center gap-2 font-medium whitespace-nowrap">
      <span className={`w-2 h-2 rounded-full shrink-0 ${DEPT_DOT[dept] ?? 'bg-green-600'}`} />
      {name}
    </div>
  );
}

export default function KpiTab() {
  const qc = useQueryClient();
  const { can } = usePermissions();
  const canWrite = can('production:write');
  const canDelete = can('production:delete');

  const now = new Date();
  const [view, setView] = useState<View>('day');
  const [day, setDay] = useState(isoDate(now));
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [addOpen, setAddOpen] = useState(false);
  const [rateModal, setRateModal] = useState<PieceRate | 'new' | null>(null);
  const [voidEntry, setVoidEntry] = useState<PieceWork | null>(null);
  const [showArchived, setShowArchived] = useState(false);

  const monthFrom = `${year}-${pad2(month)}-01`;
  const monthTo = `${year}-${pad2(month)}-${pad2(new Date(year, month, 0).getDate())}`;
  const YEARS = Array.from({ length: 5 }, (_, i) => now.getFullYear() - i);

  const empQ = useQuery<KpiEmployee[]>({
    queryKey: ['kpi-employees'],
    queryFn: () => api.get('/production/kpi/employees').then((r) => r.data),
  });
  const ratesQ = useQuery<PieceRate[]>({
    queryKey: ['kpi-rates', showArchived],
    queryFn: () => api.get('/production/kpi/rates', { params: { include_archived: showArchived } }).then((r) => r.data),
  });
  const entriesQ = useQuery<PieceWork[]>({
    queryKey: ['kpi-entries', day],
    queryFn: () => api.get('/production/kpi/entries', {
      params: { date_from: day, date_to: day },
    }).then((r) => r.data),
    enabled: view === 'day',
  });
  const summaryQ = useQuery<KpiSummary>({
    queryKey: ['kpi-summary', monthFrom, monthTo],
    queryFn: () => api.get('/production/kpi/summary', {
      params: { date_from: monthFrom, date_to: monthTo },
    }).then((r) => r.data),
    enabled: view === 'month',
  });

  const rates = useMemo(() => ratesQ.data ?? [], [ratesQ.data]);
  const entries = useMemo(() => entriesQ.data ?? [], [entriesQ.data]);
  // Ishbay ish turi bor bo'limlargina ko'rsatiladi — masalan ofis xodimlariga ish
  // turi kiritilmagan bo'lsa, ular bo'sh qatorlar bilan jadvalni to'ldirmaydi.
  // Yozuvi bor xodim esa baribir ko'rinadi (pastdagi dayRows / monthRows).
  // Hali birorta ish turi bo'lmasa — hamma xodim ko'rinadi (sahifa bo'sh qolmasin).
  const allEmployees = useMemo(() => empQ.data ?? [], [empQ.data]);
  const employees = useMemo(() => {
    const depts = new Set(rates.map((r) => r.department_type));
    if (depts.size === 0) return allEmployees;
    return allEmployees.filter((e) => depts.has(deptOf(e.department_type)));
  }, [allEmployees, rates]);

  function refresh() {
    qc.invalidateQueries({ queryKey: ['kpi-entries'] });
    qc.invalidateQueries({ queryKey: ['kpi-summary'] });
    qc.invalidateQueries({ queryKey: ['kpi-rates'] });
  }

  async function confirmVoid() {
    if (!voidEntry) return;
    try {
      await api.delete(`/production/kpi/entries/${voidEntry.id}`);
      toast.success("O'chirildi");
      refresh();
    } catch (e: any) {
      toast.error(e?.response?.data?.detail || 'Xatolik yuz berdi');
    } finally {
      setVoidEntry(null);
    }
  }

  async function toggleArchive(r: PieceRate) {
    try {
      await api.patch(`/production/kpi/rates/${r.id}`, {
        status: r.status === 'active' ? 'archived' : 'active',
      });
      toast.success(r.status === 'active' ? 'Arxivga olindi' : 'Qayta faollashtirildi');
      refresh();
    } catch (e: any) {
      toast.error(e?.response?.data?.detail || 'Xatolik yuz berdi');
    }
  }

  // --- Kunlik: har xodim qatori (ishi yo'qlari ham ko'rinadi) ---------------
  const dayRows = useMemo(() => {
    const byEmp = new Map<string, PieceWork[]>();
    for (const e of entries) {
      const list = byEmp.get(e.employee_id);
      if (list) list.push(e); else byEmp.set(e.employee_id, [e]);
    }
    const rows = employees.map((emp) => ({
      id: emp.id, name: emp.full_name, dept: emp.department_type, items: byEmp.get(emp.id) ?? [],
    }));
    // Ro'yxatda yo'q (masalan bo'limi o'zgargan) xodimning yozuvi ham yo'qolmasin
    for (const [id, items] of byEmp) {
      if (!employees.some((e) => e.id === id)) {
        rows.push({ id, name: items[0].employee_name, dept: items[0].department_type, items });
      }
    }
    return rows;
  }, [employees, entries]);
  const dayQty = entries.reduce((s, e) => s + e.quantity, 0);
  const dayAmount = entries.reduce((s, e) => s + Number(e.amount), 0);
  const dayWorked = dayRows.filter((r) => r.items.length).length;

  // --- Oylik: xulosa + ishi yo'q xodimlar (0) ------------------------------
  const monthRows = useMemo(() => {
    const rows = [...(summaryQ.data?.employees ?? [])];
    for (const emp of employees) {
      if (!rows.some((r) => r.employee_id === emp.id)) {
        rows.push({
          employee_id: emp.id, full_name: emp.full_name, department_type: emp.department_type,
          work_days: 0, quantity: 0, amount: '0', items: [],
        });
      }
    }
    return rows.sort((a, b) => Number(b.amount) - Number(a.amount) || a.full_name.localeCompare(b.full_name));
  }, [summaryQ.data, employees]);
  const monthTotal = Number(summaryQ.data?.total_amount ?? 0);
  const monthWorked = monthRows.filter((r) => Number(r.amount) > 0).length;

  const dayGroups = groupByDept(dayRows, (r) => r.dept);
  const monthGroups = groupByDept(monthRows, (r) => r.department_type);
  const rateGroups = groupByDept(rates, (r) => r.department_type);
  const sumAmount = <T,>(list: T[], f: (x: T) => number) => list.reduce((s, x) => s + f(x), 0);

  const segBtn = (active: boolean, first: boolean) =>
    'px-2.5 py-1.5 transition-colors ' + (first ? '' : 'border-l border-black/10 ') +
    (active ? 'bg-primary text-white' : 'text-ink-soft hover:bg-black/5');

  return (
    <Card
      title="Ishbay / KPI"
      action={
        <div className="flex items-center gap-2 flex-wrap justify-end">
          <div className="inline-flex rounded-button border border-black/10 overflow-hidden text-xs font-medium">
            <button className={segBtn(view === 'day', true)} onClick={() => setView('day')}>Kunlik</button>
            <button className={segBtn(view === 'month', false)} onClick={() => setView('month')}>Oylik KPI</button>
            <button className={segBtn(view === 'rates', false)} onClick={() => setView('rates')}>Ish narxlari</button>
          </div>
          {canWrite && (view === 'rates' ? (
            <button className="btn-primary text-sm py-1.5" onClick={() => setRateModal('new')}>
              <Plus size={16} /> Ish turi
            </button>
          ) : (
            <button className="btn-primary text-sm py-1.5" onClick={() => setAddOpen(true)}>
              <Plus size={16} /> Ish qoʻshish
            </button>
          ))}
        </div>
      }
    >
      {/* Filtrlar */}
      <div className="flex items-center gap-2 flex-wrap mb-4">
        {view === 'day' && (
          <>
            <span className="text-sm text-ink-soft inline-flex items-center gap-1.5">
              <CalendarDays size={15} /> Sana:
            </span>
            <input type="date" className="input w-40" value={day}
                   onChange={(e) => e.target.value && setDay(e.target.value)} />
          </>
        )}
        {view === 'month' && (
          <>
            <span className="text-sm text-ink-soft inline-flex items-center gap-1.5">
              <CalendarDays size={15} /> Davr:
            </span>
            <select className="input w-36" value={month} onChange={(e) => setMonth(Number(e.target.value))}>
              {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
            <select className="input w-24" value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {YEARS.map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
          </>
        )}
        {view === 'rates' && (
          <label className="text-sm text-ink-soft inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
            Arxivdagilarni ham koʻrsatish
          </label>
        )}
      </div>

      {view === 'day' && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-4">
            <Stat label="Ish yozilgan xodim" value={`${dayWorked} / ${employees.length}`} tone="primary" />
            <Stat label="Bajarilgan ish" value={`${dayQty} dona`} tone="accent" />
            <Stat label="KPI summa" value={num(dayAmount)} tone="success" />
            <Stat label="Oʻrtacha (1 xodimga)" value={num(dayWorked ? dayAmount / dayWorked : 0)} tone="warning" />
          </div>
          {entriesQ.isLoading || empQ.isLoading ? (
            <div className="py-10 text-center text-ink-soft text-sm">Yuklanmoqda…</div>
          ) : dayRows.length === 0 ? (
            <EmptyState title="Xodim yoʻq"
                        description="Avval «Ish narxlari»da ish turi qoʻshing — shu boʻlim xodimlari shu yerda chiqadi" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-ink-soft border-b border-black/5">
                  <tr>
                    <th className="py-2 pr-3">Xodim</th>
                    <th className="py-2 pr-3">Qilgan ishlari — {formatDate(day)}</th>
                    <th className="py-2 pr-3 text-right">Soni</th>
                    <th className="py-2 pr-3 text-right">KPI summa</th>
                  </tr>
                </thead>
                <tbody>
                  {dayGroups.map(([g, rows]) => (
                  <Fragment key={g}>
                  <GroupHead dept={g} colSpan={4}>
                    {' · '}{rows.length} xodim{' · '}
                    <b className="tabular-nums">{num(sumAmount(rows, (r) => sumAmount(r.items, (e) => Number(e.amount))))}</b> soʻm
                  </GroupHead>
                  {rows.map((r) => {
                    const qty = r.items.reduce((s, e) => s + e.quantity, 0);
                    const amount = r.items.reduce((s, e) => s + Number(e.amount), 0);
                    return (
                      <tr key={r.id} className="border-b border-black/5 hover:bg-black/5">
                        <td className="py-2 pr-3 align-top"><EmpName name={r.name} dept={r.dept} /></td>
                        <td className="py-2 pr-3">
                          {r.items.length === 0 ? <span className="text-ink-soft">—</span> : (
                            <div className="flex flex-wrap gap-1">
                              {r.items.map((e) => (
                                <span key={e.id}
                                      title={[e.unit_code && `Kotyol ID: ${e.unit_code}`, e.created_by_name && `Kiritdi: ${e.created_by_name}`].filter(Boolean).join(' · ') || undefined}
                                      className="badge bg-primary/10 text-primary whitespace-nowrap gap-1">
                                  {e.rate_name} ×{e.quantity}
                                  <span className="text-ink-soft font-normal">= {num(e.amount)}</span>
                                  {canDelete && (
                                    <button onClick={() => setVoidEntry(e)} title="Oʻchirish"
                                            className="ml-0.5 text-danger/70 hover:text-danger">
                                      <X size={12} />
                                    </button>
                                  )}
                                </span>
                              ))}
                            </div>
                          )}
                        </td>
                        <td className="py-2 pr-3 text-right tabular-nums align-top">{qty || '—'}</td>
                        <td className={'py-2 pr-3 text-right tabular-nums font-semibold align-top ' + (amount ? 'text-success' : 'text-ink-soft')}>
                          {amount ? num(amount) : '—'}
                        </td>
                      </tr>
                    );
                  })}
                  </Fragment>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t-2 border-black/10 font-semibold">
                    <td className="py-2 pr-3">Jami</td>
                    <td />
                    <td className="py-2 pr-3 text-right tabular-nums">{dayQty}</td>
                    <td className="py-2 pr-3 text-right tabular-nums text-success">{num(dayAmount)}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
          <p className="mt-3 text-xs text-ink-soft">
            Xodimga qilgan ishi uchun hisoblanadi: soni × ish narxi. Bu hisob HR oylikka taʼsir qilmaydi.
          </p>
        </>
      )}

      {view === 'month' && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-4">
            <Stat label="Eng yuqori KPI" value={monthTotal > 0 ? monthRows[0]?.full_name ?? '—' : '—'} tone="primary" />
            <Stat label="Oy davomida ish" value={`${summaryQ.data?.total_quantity ?? 0} dona`} tone="accent" />
            <Stat label="Oylik KPI jami" value={num(monthTotal)} tone="success" />
            <Stat label="Oʻrtacha (1 xodimga)"
                  value={num(monthWorked ? monthTotal / monthWorked : 0)}
                  tone="warning" />
          </div>
          {summaryQ.isLoading || empQ.isLoading ? (
            <div className="py-10 text-center text-ink-soft text-sm">Yuklanmoqda…</div>
          ) : monthRows.length === 0 ? (
            <EmptyState title="Bu davrda yozuv yoʻq" description="Boshqa oy yoki boʻlimni tanlang" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-ink-soft border-b border-black/5">
                  <tr>
                    <th className="py-2 pr-3">#</th>
                    <th className="py-2 pr-3">Xodim</th>
                    <th className="py-2 pr-3 text-right">Ish kuni</th>
                    <th className="py-2 pr-3">Asosiy ishlar</th>
                    <th className="py-2 pr-3 text-right">Jami ish</th>
                    <th className="py-2 pr-3 text-right">Oʻrtacha kunlik</th>
                    <th className="py-2 pr-3 text-right">Oyga KPI summa</th>
                    <th className="py-2 pr-3">Boʻlimdagi ulushi</th>
                  </tr>
                </thead>
                <tbody>
                  {monthGroups.map(([g, rows]) => {
                  // Reyting va ulush — shu bo'lim ichida
                  const groupTotal = sumAmount(rows, (r) => Number(r.amount));
                  const monthMax = Math.max(0, ...rows.map((r) => Number(r.amount)));
                  return (
                  <Fragment key={g}>
                  <GroupHead dept={g} colSpan={8}>
                    {' · '}{rows.length} xodim{' · '}
                    <b className="tabular-nums">{num(groupTotal)}</b> soʻm
                  </GroupHead>
                  {rows.map((r, i) => {
                    const amount = Number(r.amount);
                    return (
                      <tr key={r.employee_id} className="border-b border-black/5 hover:bg-black/5">
                        <td className="py-2 pr-3 text-ink-soft">{i + 1}</td>
                        <td className="py-2 pr-3"><EmpName name={r.full_name} dept={r.department_type} /></td>
                        <td className="py-2 pr-3 text-right tabular-nums">{r.work_days || '—'}</td>
                        <td className="py-2 pr-3">
                          {r.items.length === 0 ? <span className="text-ink-soft">—</span> : (
                            <div className="flex flex-wrap gap-1">
                              {r.items.slice(0, 3).map((it) => (
                                <span key={it.rate_id} className="badge bg-primary/10 text-primary whitespace-nowrap">
                                  {it.rate_name} ×{it.quantity}
                                </span>
                              ))}
                              {r.items.length > 3 && (
                                <span className="badge bg-black/5 text-ink-soft"
                                      title={r.items.slice(3).map((it) => `${it.rate_name} ×${it.quantity}`).join(', ')}>
                                  +{r.items.length - 3}
                                </span>
                              )}
                            </div>
                          )}
                        </td>
                        <td className="py-2 pr-3 text-right tabular-nums">{r.quantity ? `${r.quantity} dona` : '—'}</td>
                        <td className="py-2 pr-3 text-right tabular-nums text-ink-soft">
                          {r.work_days ? num(amount / r.work_days) : '—'}
                        </td>
                        <td className={'py-2 pr-3 text-right tabular-nums font-semibold ' + (amount ? 'text-success' : 'text-ink-soft')}>
                          {amount ? num(amount) : '—'}
                        </td>
                        <td className="py-2 pr-3 min-w-[110px]">
                          <div className="text-xs text-ink-soft tabular-nums">
                            {groupTotal ? Math.round((amount / groupTotal) * 100) : 0}%
                          </div>
                          <div className="h-1.5 rounded-full bg-black/5 overflow-hidden mt-1">
                            <div className={`h-full rounded-full ${DEPT_DOT[g]}`}
                                 style={{ width: `${monthMax ? (amount / monthMax) * 100 : 0}%` }} />
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                  </Fragment>
                  );
                  })}
                </tbody>
                <tfoot>
                  <tr className="border-t-2 border-black/10 font-semibold">
                    <td /><td className="py-2 pr-3">Jami</td><td /><td />
                    <td className="py-2 pr-3 text-right tabular-nums">{summaryQ.data?.total_quantity ?? 0} dona</td>
                    <td />
                    <td className="py-2 pr-3 text-right tabular-nums text-success">{num(monthTotal)}</td>
                    <td />
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
          <p className="mt-3 text-xs text-ink-soft">
            {MONTHS[month - 1]} {year} boʻyicha har xodimning qilgan ishi va KPI summasi. HR oylikka taʼsir qilmaydi.
          </p>
        </>
      )}

      {view === 'rates' && (
        <>
          {ratesQ.isLoading ? (
            <div className="py-10 text-center text-ink-soft text-sm">Yuklanmoqda…</div>
          ) : rates.length === 0 ? (
            <EmptyState title="Ish turi yoʻq"
                        description={canWrite ? "«Ish turi» tugmasi bilan birinchisini qoʻshing" : 'Hozircha ish turlari kiritilmagan'} />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-ink-soft border-b border-black/5">
                  <tr>
                    <th className="py-2 pr-3">Ish turi</th>
                    <th className="py-2 pr-3">Mahsulot</th>
                    <th className="py-2 pr-3 text-right">1 dona narxi</th>
                    <th className="py-2 pr-3">Holat</th>
                    <th className="py-2 pr-3"></th>
                  </tr>
                </thead>
                <tbody>
                  {rateGroups.map(([g, list]) => (
                  <Fragment key={g}>
                  <GroupHead dept={g} colSpan={5}>{' · '}{list.length} ta ish turi</GroupHead>
                  {list.map((r) => (
                    <tr key={r.id} className={'border-b border-black/5 hover:bg-black/5 ' + (r.status === 'archived' ? 'text-ink-soft' : '')}>
                      <td className="py-2 pr-3 font-medium">{r.name}</td>
                      <td className="py-2 pr-3">{r.product_label || '—'}</td>
                      <td className="py-2 pr-3 text-right tabular-nums font-semibold">{num(r.price)} soʻm</td>
                      <td className="py-2 pr-3">
                        {r.status === 'active'
                          ? <span className="badge bg-success/10 text-success">Faol</span>
                          : <span className="badge bg-black/5 text-ink-soft">Arxiv</span>}
                      </td>
                      <td className="py-2 pr-3 text-right">
                        {canWrite && (
                          <div className="flex items-center justify-end gap-1">
                            <button onClick={() => setRateModal(r)} title="Tahrirlash"
                                    className="p-1 rounded hover:bg-primary/10 text-primary">
                              <Pencil size={14} />
                            </button>
                            <button onClick={() => toggleArchive(r)}
                                    title={r.status === 'active' ? 'Arxivga olish' : 'Qayta faollashtirish'}
                                    className="p-1 rounded hover:bg-warning/10 text-warning">
                              {r.status === 'active' ? <Archive size={14} /> : <ArchiveRestore size={14} />}
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                  </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="mt-3 text-xs text-ink-soft">
            Narx oʻzgarsa, yangi narx faqat yangi yozuvlarga qoʻllanadi — oʻtgan kunlar hisobi oʻzgarmaydi.
            Ish turi oʻchirilmaydi, arxivga olinadi.
          </p>
        </>
      )}

      {addOpen && (
        <PieceWorkModal
          defaultDate={view === 'day' ? day : isoDate(now)}
          employees={allEmployees}
          rates={rates.filter((r) => r.status === 'active')}
          onClose={() => setAddOpen(false)}
          onSaved={(d) => { setAddOpen(false); refresh(); if (view === 'day') setDay(d); }}
        />
      )}
      {rateModal && (
        <RateModal
          rate={rateModal === 'new' ? null : rateModal}
          defaultDept="assembly"
          onClose={() => setRateModal(null)}
          onSaved={() => { setRateModal(null); refresh(); }}
        />
      )}
      <ConfirmModal
        open={!!voidEntry}
        title="Yozuvni oʻchirish"
        message={voidEntry
          ? `${voidEntry.employee_name}: ${voidEntry.rate_name} ×${voidEntry.quantity} (${num(voidEntry.amount)} soʻm) oʻchirilsinmi?`
          : ''}
        confirmText="Oʻchirish"
        onConfirm={confirmVoid}
        onCancel={() => setVoidEntry(null)}
      />
    </Card>
  );
}

// --------------------------------------------------------------------------- //
// Ish qo'shish modali (ProductionModal uslubida)
// --------------------------------------------------------------------------- //
function PieceWorkModal({ defaultDate, employees, rates, onClose, onSaved }: {
  defaultDate: string; employees: KpiEmployee[]; rates: PieceRate[];
  onClose: () => void; onSaved: (date: string) => void;
}) {
  const [date, setDate] = useState(defaultDate);
  const [employeeId, setEmployeeId] = useState('');
  const [rateId, setRateId] = useState('');
  const [qty, setQty] = useState(1);
  const [unitCode, setUnitCode] = useState('');
  const [saving, setSaving] = useState(false);

  const emp = employees.find((e) => e.id === employeeId);
  // Xodim bo'limiga mos ish turlari; mosi bo'lmasa — hammasi
  const deptRates = emp ? rates.filter((r) => r.department_type === emp.department_type) : rates;
  const rateOptions = deptRates.length ? deptRates : rates;
  const rate = rateOptions.find((r) => r.id === rateId);
  const total = rate ? Number(rate.price) * (qty || 0) : 0;

  async function save() {
    if (!employeeId) return toast.error('Xodimni tanlang');
    if (!rate) return toast.error('Ish turini tanlang');
    if (!qty || qty < 1) return toast.error('Sonini kiriting');
    setSaving(true);
    try {
      await api.post('/production/kpi/entries', {
        work_date: date, employee_id: employeeId, rate_id: rate.id, quantity: qty,
        unit_code: unitCode.trim() || null,
      });
      toast.success('Saqlandi');
      onSaved(date);
    } catch (e: any) {
      toast.error(e?.response?.data?.detail || 'Xatolik yuz berdi');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div className="bg-card rounded-lg shadow-xl w-full max-w-md" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-black/5">
          <h3 className="font-semibold text-base flex items-center gap-2">
            <Factory size={18} className="text-primary" /> Ish qoʻshish
          </h3>
          <button onClick={onClose} className="p-1 rounded hover:bg-black/5 text-ink/50"><X size={18} /></button>
        </div>
        <div className="px-5 py-4 space-y-3">
          <div>
            <label className="text-xs text-ink-soft">Sana</label>
            <input type="date" className="input w-full mt-1" value={date}
                   onChange={(e) => e.target.value && setDate(e.target.value)} />
          </div>
          <div>
            <label className="text-xs text-ink-soft">Xodim</label>
            <select className="input w-full mt-1" value={employeeId}
                    onChange={(e) => { setEmployeeId(e.target.value); setRateId(''); }}>
              <option value="">— tanlang —</option>
              {groupByDept(employees, (e) => e.department_type).map(([g, list]) => (
                <optgroup key={g} label={DEPT_LABEL[g]}>
                  {list.map((e) => <option key={e.id} value={e.id}>{e.full_name}</option>)}
                </optgroup>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div className="col-span-2">
              <label className="text-xs text-ink-soft">Ish turi</label>
              <select className="input w-full mt-1" value={rateId} onChange={(e) => setRateId(e.target.value)}>
                <option value="">— tanlang —</option>
                {rateOptions.map((r) => (
                  <option key={r.id} value={r.id}>{r.name} — {num(r.price)}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs text-ink-soft">Soni</label>
              <input type="number" min={1} className="input w-full mt-1" value={qty || ''}
                     onChange={(e) => setQty(Math.max(0, Math.floor(Number(e.target.value) || 0)))} />
            </div>
          </div>
          {rates.length === 0 && (
            <p className="text-xs text-warning">Avval «Ish narxlari» boʻlimida ish turini qoʻshing.</p>
          )}
          <div>
            <label className="text-xs text-ink-soft">Kotyol ID raqami (ixtiyoriy)</label>
            <input className="input w-full mt-1 font-mono" placeholder="masalan: KT-001"
                   value={unitCode} onChange={(e) => setUnitCode(e.target.value)} />
          </div>
          <div className="rounded-button border border-success/25 bg-success/10 text-success px-3 py-2 text-sm flex justify-between">
            <span>Xodimga hisoblanadi:</span>
            <b className="tabular-nums">{num(total)} soʻm</b>
          </div>
        </div>
        <div className="px-5 py-3 border-t border-black/5 flex justify-end gap-2">
          <button onClick={onClose} className="px-3 py-1.5 text-sm rounded-button border border-black/10 hover:bg-black/5">
            Bekor qilish
          </button>
          <button onClick={save} disabled={saving}
                  className="px-4 py-1.5 text-sm rounded-button font-medium bg-primary text-white hover:bg-primary/90 disabled:opacity-50">
            {saving ? 'Saqlanmoqda…' : 'Saqlash'}
          </button>
        </div>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- //
// Ish turi (narx) modali
// --------------------------------------------------------------------------- //
function RateModal({ rate, defaultDept, onClose, onSaved }: {
  rate: PieceRate | null; defaultDept: Dept; onClose: () => void; onSaved: () => void;
}) {
  const [name, setName] = useState(rate?.name ?? '');
  const [product, setProduct] = useState(rate?.product_label ?? '');
  const [dept, setDept] = useState<Dept>(rate?.department_type ?? defaultDept);
  const [price, setPrice] = useState(rate ? Number(rate.price) : 0);
  const [saving, setSaving] = useState(false);

  async function save() {
    if (!name.trim()) return toast.error('Ish turi nomini kiriting');
    if (!price || price <= 0) return toast.error('Narxni kiriting');
    setSaving(true);
    const body = { name: name.trim(), product_label: product.trim() || null, department_type: dept, price };
    try {
      if (rate) await api.patch(`/production/kpi/rates/${rate.id}`, body);
      else await api.post('/production/kpi/rates', body);
      toast.success('Saqlandi');
      onSaved();
    } catch (e: any) {
      toast.error(e?.response?.data?.detail || 'Xatolik yuz berdi');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div className="bg-card rounded-lg shadow-xl w-full max-w-md" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-black/5">
          <h3 className="font-semibold text-base flex items-center gap-2">
            <Factory size={18} className="text-primary" /> {rate ? 'Ish turini tahrirlash' : 'Yangi ish turi'}
          </h3>
          <button onClick={onClose} className="p-1 rounded hover:bg-black/5 text-ink/50"><X size={18} /></button>
        </div>
        <div className="px-5 py-4 space-y-3">
          <div>
            <label className="text-xs text-ink-soft">Ish turi nomi</label>
            <input className="input w-full mt-1" placeholder="masalan: Obshivka" value={name}
                   onChange={(e) => setName(e.target.value)} autoFocus />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-ink-soft">Mahsulot (ixtiyoriy)</label>
              <input className="input w-full mt-1" placeholder="Kotyol" value={product}
                     onChange={(e) => setProduct(e.target.value)} />
            </div>
            <div>
              <label className="text-xs text-ink-soft">Boʻlim</label>
              <select className="input w-full mt-1" value={dept} onChange={(e) => setDept(e.target.value as Dept)}>
                <option value="assembly">{DEPT_LABEL.assembly}</option>
                <option value="production">{DEPT_LABEL.production}</option>
                <option value="office">{DEPT_LABEL.office}</option>
              </select>
            </div>
          </div>
          <div>
            <label className="text-xs text-ink-soft">1 dona narxi</label>
            <div className="mt-1"><MoneyInput value={price} onChange={setPrice} suffix="soʻm" className="input w-full" /></div>
          </div>
          {rate && (
            <p className="text-xs text-ink-soft">Yangi narx faqat bundan keyingi yozuvlarga qoʻllanadi.</p>
          )}
        </div>
        <div className="px-5 py-3 border-t border-black/5 flex justify-end gap-2">
          <button onClick={onClose} className="px-3 py-1.5 text-sm rounded-button border border-black/10 hover:bg-black/5">
            Bekor qilish
          </button>
          <button onClick={save} disabled={saving}
                  className="px-4 py-1.5 text-sm rounded-button font-medium bg-primary text-white hover:bg-primary/90 disabled:opacity-50">
            {saving ? 'Saqlanmoqda…' : 'Saqlash'}
          </button>
        </div>
      </div>
    </div>
  );
}
