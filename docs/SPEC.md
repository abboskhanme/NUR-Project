# SPEC — Kirim-chiqim (ombor nazorati)

Status: approved by user 2026-12-01. Module key: `ombor`. Menu: **Ta'minot** (`/ombor`; was «Kirim-chiqim»).

2026-12-02 (user): ichki/tashqi split removed — one common Ta'minot (migration 20261202_04 merges «tashqi»
into «ichki», origin kept in `legacy_scope`). The old Ta'minot page stays only for supplier money as
**Ta'minot qarzlari** (`/supply/ichki`, module `supply_ichki`). A kirim is one batch (partiya) that may mix
suppliers; it is always dated today, needs ≥ 1 photo, and its author cannot undo it.

## Why
Parts and materials (zapchast, metall, nasos, gorelka, kraska...) are not tracked
down to the piece and theft has started. Today the only stock figure is Ta'minot's
`[−] qoldiq [+]` counter: anyone with supply rights changes it, nobody records who
received or who took what. This module makes every unit that enters or leaves the
warehouse a signed, immutable document.

## Principles
1. **One catalog** — the items are Ta'minot products (`taminot_products`). No new catalog.
2. **Separation of duties** — the ta'minotchi registers a purchase (money/debt stays in
   Ta'minot). Stock grows only when the **omborchi counts and confirms** the load.
   Expected vs counted difference is visible and alerted.
3. **Append-only ledger** — `ombor_movements` is never updated or deleted.
   `qoldiq(product) = Σ ombor_movements.qty`.
4. **Confirmed documents are immutable** — no edit, no delete. Only *storno*
   (`ombor:approve`, mandatory reason) which writes reversing movements; the original
   stays visible, struck through.
5. **Stock never goes negative** — an issue (or a storno) that would push any product
   below 0 is refused. Wrong figures are fixed only through an inventory count.
6. **Every issue names a person** — the HR employee who received the parts, and why.

## Data model (all new tables, migration `20261202_01`)
| Table | Purpose |
|---|---|
| `ombor_receipts` | Kirim document: `number`, `doc_date`, `source` (supplier/return/other), `supplier_id?`, `employee_id?` (return from), `delivered_by` (text), `note`, `status` (confirmed/cancelled), cancel audit |
| `ombor_receipt_lines` | `product_id`, `expected_qty?` (from the Ta'minot purchase), `qty` (counted), `unit_price`, `currency`, `taminot_tx_id?` UNIQUE, `note` |
| `ombor_issues` | Chiqim document: `number`, `doc_date`, `employee_id` (required), `purpose` (production/service/order/other), `service_ticket_id?`, `order_id?`, `note` (required for other), `status`, cancel audit |
| `ombor_issue_lines` | `product_id`, `qty`, `unit_price`, `currency`, `note` |
| `ombor_counts` | Inventarizatsiya: `number`, `count_date`, `scope?`, `responsible_employee_id?`, `note`, `status` (draft/confirmed/cancelled) |
| `ombor_count_lines` | `product_id`, `system_qty` (snapshot at confirm), `counted_qty?`, `diff`, `unit_price`, `currency` |
| `ombor_movements` | Ledger: `product_id`, `qty` (signed), `kind` (opening/receipt/issue/count/cancel), `doc_type`, `doc_id`, `line_id`, `occurred_on`, `unit_price`, `currency`, `created_by_id` |
| `ombor_attachments` | Nakladnoy/photo per document (`owner_type`, `owner_id`, bytes in DB like `product_images`, ≤ 8 MB, image/pdf) |
| `ombor_norm_links` | Costing material → Ta'minot product (+ `factor` for unit conversion) for the norm report |

Migration also: writes an **opening balance** movement per live Ta'minot product equal to
its current Ta'minot qoldiq, and stores the go-live time in `system_settings`
(`OMBOR_STARTED_AT`). Only purchases created after go-live become "pending loads".

## Flows
- **Kutilayotgan yuklar (pending loads)** — Ta'minot `purchase` transactions after go-live,
  not archived, not yet linked to a receipt line. Grouped by (supplier, created_at) = one
  delivery. Omborchi opens it, counts each line, attaches the nakladnoy photo, confirms.
  Extra products not in the purchase can be added. Qty 0 = never arrived.
- **Kirim without a purchase** — return from an employee (`source=return`, employee
  required) or other (`note` required). Does not touch money.
- **Chiqim** — employee + purpose + lines; refused if any line exceeds stock.
- **Inventarizatsiya** — create draft (all products of a scope / supplier or chosen ones),
  enter counted figures over time, confirm (`ombor:approve`): system qty is re-snapshotted
  at confirm, diffs become `count` movements; shortage value is attributed to the
  responsible employee.
- **Storno** — any confirmed doc, `ombor:approve`, reason required, refused if it would
  make stock negative.

## Reports (`/ombor` tabs)
Qoldiq · Kirim (pending + history) · Chiqim · Inventarizatsiya · Hisobotlar:
1. Harakatlar jurnali — every movement, filters (product, kind, employee, date), running
   balance when one product is selected. Excel export.
2. Xodimlar bo'yicha chiqim — per employee × product, qty and value, period.
3. Norma vs fakt — kotyols produced in the period (`production_records`, category kotyol)
   matched to `main` product recipes by (model, kvm); recipe material qty × count ×
   link factor = expected; vs issues with purpose=production. Unmatched production and
   unlinked materials are listed.
4. Kamomad — confirmed count diffs, by responsible employee.
5. Ta'minot ↔ Ombor — per product: purchased in Ta'minot vs received by omborchi
   (after go-live), plus pending loads older than 2 days.

## Alerts (Telegram, to `ERP_BOT_ADMIN_CHAT_IDS`, best-effort, background)
- receipt confirmed with any line ≠ expected
- issue whose value ≥ `OMBOR_ALERT_ISSUE_UZS` (USD converted by latest rate)
- stock fell to/below `min_qty` after an issue
- count confirmed with a shortage
- any storno
Toggle `OMBOR_ALERTS_ENABLED`; both settings in Tizim sozlamalari → "Kirim-chiqim".

## Permissions — module `ombor`
| Verb | Gives |
|---|---|
| read | all tabs and reports |
| write | create receipts (incl. accepting pending loads), issues, count drafts, attachments |
| approve | confirm counts, storno, norm links |
| export | Excel |
No role gets `ombor` automatically (wildcards excepted) — granting it to the
ta'minotchi would defeat the separation of duties. Super-admin assigns it.

## Ta'minot page change (approved)
The qoldiq cell shows the **ombor qoldiq** read-only; the `[−]`/`[+]` buttons are removed.
Ta'minot backend endpoints stay (old data, reports) — additive only.

## Out of scope (phase 2)
Automatic deduction on production; barcode/QR; finished boilers (already in Ombor
/warehouse); per-location (multi-warehouse) stock.
