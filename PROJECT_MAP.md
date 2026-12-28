# Oudex Project Map

This file is a fast orientation map for AI coding assistants and human developers.
Read this first before scanning the whole codebase.

The goal is to help an assistant locate the right files quickly, understand the business flow, and avoid re-analyzing the entire project for common tasks.

## 0. Collaboration Rule

This repository may be edited by more than one model or developer.

Mandatory rule before any code change:

1. Read this file first.
2. Identify the exact module concerned.
3. Open only the relevant files.
4. Avoid making assumptions from old context alone.

Mandatory rule after any completed code change:

1. Update this file if the project map, business logic, workflow, or important file ownership changed.
2. Add or adjust the relevant section so the next model does not have to rediscover the same logic.
3. Keep notes concise, practical, and factual.
4. Record what changed for the user in [CHANGELOG.md](CHANGELOG.md).

This file is intended to be the shared memory layer for all future contributors.

## 1. Product Summary

Oudex is a desktop business application for export/trade operations.
The visible product subtitle is translated through `app_subtitle`: "Plateforme de gestion commerciale et documentaire".

Main workflow:

1. Référentiels
2. Expéditions
3. Dédouanement
4. Liquidations partenaire
5. Factures
6. Paiements
7. Dettes / contrôle / export

Current UI is Qt / PySide6 only.
The legacy Tk / CustomTkinter UI has been removed from the active code path.

## 2. Entry Points

- Main launcher: [main_qt.py](main_qt.py)
- Main window: [app/qt_ui/main_window.py](app/qt_ui/main_window.py)
- Version file: [app/version.py](app/version.py)
- Branding / app identity: [app/branding.py](app/branding.py)
- Database bootstrap and storage logic: [app/db.py](app/db.py)

Important:

- `main_qt.py` creates `QApplication`, applies the language (`i18n.manager().apply_to_application()` needs the application to exist), initializes `DB()`, then opens `OudexMainWindow`. `ErrorReporter` replaces `sys.excepthook`: every unexpected error is logged, the same one is shown at most once every 10 seconds.
- The app starts maximized by default.
- New installs store the active database under `%APPDATA%\Oudex`.
- Upgraded installs keep using the legacy `%APPDATA%\TradeManagerPro` folder when it already contains the active database and `%APPDATA%\Oudex` does not. This is intentional to avoid opening an empty DB after an OTA rename update.
- `OUDEX_DATA` names another folder that holds the `Oudex` data folder (demonstration, validation). Excel keeps working, which is not the case when `%APPDATA%` itself is redirected.
- `RESET_DB_ON_FIRST_RUN` beside the program starts an empty database once. The marker is removed first and the former database is renamed `….before_reset_…`, never deleted.

## 3. Runtime Architecture

### 3.1 Core layers

- Database / schema / migrations:
  - [app/db.py](app/db.py)
  - `DB.exec()` auto-commits only when no managed transaction is active.
  - `DB.transaction()` provides atomic write blocks and uses SQLite `SAVEPOINT`s for safe nested transactions.
- Business queries and transactional logic:
  - [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)
- Main shell / navigation / background services:
  - [app/qt_ui/main_window.py](app/qt_ui/main_window.py)
  - Sidebar bottom utilities are intentionally compact and non-scrollable so language, guide, video, and developer info stay visible together. The list of pages is in the scrolling part (`NavigationItemPosition.SCROLL`), so `Paramètres` stays visible on a 1366×768 screen.
  - `PAGES` is the list of pages; `_LazyPageHost` creates a page when it is first opened; `_PageWindow` holds what both windows share (current page, search, `F5`).
  - `_StartupUpdateCheck` asks the update server once after the start, outside the interface thread.
- Slow jobs:
  - [app/qt_ui/services/background.py](app/qt_ui/services/background.py) — `BackgroundTask(job)` with `succeeded`, `failed`, `progress` and `cancel()`. Use it for every network request or download, and never terminate a thread.
- Window helpers:
  - [app/qt_ui/compat.py](app/qt_ui/compat.py) — messages (`show_info`, `show_result` for a result with its list of problems), `wait_cursor()`, last export folder, `set_style()`.
- Qt pages:
  - [app/qt_ui/pages](app/qt_ui/pages)
- Qt dialogs:
  - [app/qt_ui/dialogs](app/qt_ui/dialogs)
- Shared widgets:
  - [app/qt_ui/widgets](app/qt_ui/widgets)
    - `attachments.py` — attachment manager and export dialogs; `copy_attachments()` returns what was copied and what failed
    - `cards.py` — SummaryChip and metric card widgets (a total in several currencies takes one line per currency)
    - `table.py` — DataTable and ContainsFilterProxyModel (column headers use wrapped painting so compact columns can show full titles without widening; full text is also available in tooltip). `DataTable` scales its widths with the font, keeps the widths chosen by the user, and overrides `selectRow()` because Qt's own selects nothing from right to left. The status column is always visible and whole; columns marked `least` give their width first
    - `detail_dialog.py` — record detail/fiche dialog
- Theme / stylesheet:
  - [app/qt_ui/theme.py](app/qt_ui/theme.py)
  - [app/qt_ui/palettes.py](app/qt_ui/palettes.py)
- Internationalisation (i18n):
  - [app/qt_ui/i18n.py](app/qt_ui/i18n.py)
- Base page (shared layout for all data pages):
  - [app/qt_ui/pages/base_page.py](app/qt_ui/pages/base_page.py)
- Shared data-page filters:
  - [app/qt_ui/pages/data_page.py](app/qt_ui/pages/data_page.py)
  - `DataPage.refresh()` reloads the active company list before reloading rows. Companies added, renamed, or deactivated from Référentiels therefore appear correctly in every already-open company filter without restarting the application; a still-valid selected company is preserved.
- Exporters:
  - [app/exporters.py](app/exporters.py)
  - [app/invoice_template_export.py](app/invoice_template_export.py)
  - [app/liquidation_pdf.py](app/liquidation_pdf.py)
  - [app/pdf_generator.py](app/pdf_generator.py)
  - [app/attachment_bundle_export.py](app/attachment_bundle_export.py)
- Shared by the exporters and the windows:
  - [app/invoice_templates.py](app/invoice_templates.py) — reads `templates/*.json` and chooses the template of a company
  - [app/invoice_data.py](app/invoice_data.py) — `load_invoice()`: one invoice with everything printed on it
  - [app/output_files.py](app/output_files.py) — `deliver(built, requested)` puts a finished file where the user asked, under a free name when the old one is still open; returns the real path
  - [app/numbers.py](app/numbers.py) — `parse_number()`: the only reader of numbers typed by the user (`1234.5`, `1 234,50`, `1,234.50`)

### 3.2 Main Qt pages

- Dashboard:
  - [app/qt_ui/pages/dashboard_page.py](app/qt_ui/pages/dashboard_page.py)
- Référentiels:
  - [app/qt_ui/pages/partners_page.py](app/qt_ui/pages/partners_page.py)
  - `PartnersPage.tabs` uses object name `ReferenceOuterTabs`
  - `ReferenceListsPage.tabs` uses object name `ReferenceInnerTabs`
- Expéditions:
  - [app/qt_ui/pages/shipments_page.py](app/qt_ui/pages/shipments_page.py)
- Dédouanement:
  - [app/qt_ui/pages/customs_page.py](app/qt_ui/pages/customs_page.py)
- Liquidations:
  - [app/qt_ui/pages/liquidations_page.py](app/qt_ui/pages/liquidations_page.py)
- Factures:
  - [app/qt_ui/pages/invoices_page.py](app/qt_ui/pages/invoices_page.py)
- Paiements:
  - [app/qt_ui/pages/payments_page.py](app/qt_ui/pages/payments_page.py)
- Dettes:
  - [app/qt_ui/pages/debts_page.py](app/qt_ui/pages/debts_page.py)
  - [app/qt_ui/pages/partner_view_page.py](app/qt_ui/pages/partner_view_page.py): one tab per window, each with the totals and the trailers, and the movements
- Export dossier fusionné:
  - [app/qt_ui/pages/attachment_merge_page.py](app/qt_ui/pages/attachment_merge_page.py)
- Paramètres:
  - [app/qt_ui/pages/settings_page.py](app/qt_ui/pages/settings_page.py)

### 3.3 Main dialogs

- Shipment form:
  - [app/qt_ui/dialogs/shipment_form_dialog.py](app/qt_ui/dialogs/shipment_form_dialog.py)
- Liquidation form:
  - [app/qt_ui/dialogs/liquidation_form_dialog.py](app/qt_ui/dialogs/liquidation_form_dialog.py)
- Invoice form:
  - [app/qt_ui/dialogs/invoice_form_dialog.py](app/qt_ui/dialogs/invoice_form_dialog.py)
- Payment form:
  - [app/qt_ui/dialogs/payment_form_dialog.py](app/qt_ui/dialogs/payment_form_dialog.py)
- Update center:
  - [app/qt_ui/dialogs/update_center_dialog.py](app/qt_ui/dialogs/update_center_dialog.py)

## 4. Database: Main Tables

Current active DB contains at least these important tables:

- `shipments`
- `shipment_final_clients`
- `customs_clearances`
- `partner_liquidations`
- `partner_liquidation_sale_lines`
- `partner_liquidation_fee_lines`
- `partner_liquidation_transfers`
- `invoices`
- `invoice_items`
- `invoice_shipment_links`
- `invoice_advance_allocations` (audit table for exact advance-invoice allocation; `target_invoice_id` can be NULL for shipment-level advance coverage)
- `payments`
- `client_payment_allocations`
- `attachments`
- `carrier_debts`
- `carrier_payments`
- `expenses`
- `companies`
- `clients`
- `suppliers`
- `currencies`
- `shipment_statuses`
- `invoice_statuses`
- `payment_methods`
- `settings`

## 5. Business Rules: Current Important Logic

### 5.0 Rules shared by every record

- **Soft delete**: `active=0`. `Repository._refuse_if_used()` refuses to delete a shipment that has a liquidation, an invoice, a customs file or payments, a liquidation that has an invoice or payments, and an invoice that has payments. Pages delete through `DataPage._try_delete()`, which shows the reason.
- **Editing keeps what is stored.** Windows pass names; `_reference_id()` resolves them and accepts an archived value when the record already had it. A window shows such a value with `select_text()`, never with `setCurrentText()`, which ignores a missing text and leaves the first entry selected. Opening and saving a record without a change must change nothing.
- **Entered text**: `_typed_number()` and `_typed_date()` refuse what they cannot read; nothing is silently stored as 0.
- **Currencies are never added together**: totals go through `money_totals(records, key)`.
- Data-layer messages are written in French, without `tr()`.

### 5.1 Expéditions

- A shipment belongs to a company and is linked either to a direct client or to a partner. The destination is required; the record gives it as `dest_kind` (`PARTNER` / `CLIENT`) and `dest_name`.
- The export number is unique among active shipments only, so the number of a deleted shipment can be used again.
- Shipment attachments are stored through `attachments` with `entity_type='shipment'`.
- Shipment list now exposes whether liquidation exists and whether related customs / invoice / payment records exist.

Relevant files:

- [app/qt_ui/pages/shipments_page.py](app/qt_ui/pages/shipments_page.py)
- [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)

### 5.2 Dédouanement

- Customs records live in `customs_clearances`.
- `customs_clearances.shipment_id` is the preferred link to the shipment. Remorque/trailer text is display/search context only and must not be used as the primary accounting key.
- In shipment filters, "Facture douane" means a real customs row exists for the same trailer/company, not just an attachment label.
- When a customs row is saved, it is resolved to the most plausible shipment by company + normalized remorque + nearest shipment date, then linked liquidations/invoices are recalculated from shipment_id. Remorque numbers can repeat across companies or across clients, so customs amounts must not be summed by remorque alone.

Relevant files:

- [app/qt_ui/pages/customs_page.py](app/qt_ui/pages/customs_page.py)
- [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)

### 5.3 Liquidations

Liquidation logic is one of the heaviest parts of the project.

Important current rules:

- `Vente` line is mandatory at business level when creating liquidation/facture.
- `TVA récupérable` is not informational; it is included in `Montant liquidation`.
- `Montant rapprochement` uses the legacy `other_manual_fees` storage column. It is added only to `Net à facturer` and must not change `Montant liquidation`, partner commission, or customs.
- In the liquidation form, `Net à facturer` is editable. A manual edit automatically recalculates `Montant rapprochement` (`other_manual_fees`) as the difference between the entered net amount and the canonical net amount before rapprochement. This preserves the existing liquidation formula and avoids storing a second competing net formula.
- The liquidation form and save path must resolve `Dédouanement importé` through `shipment_id` / `liquidation_id`, not remorque alone. Repeated remorque numbers across companies or clients must not change `Montant rapprochement`; `other_manual_fees` remains only the manual rapprochement adjustment.
- Dédouanement is never split between liquidations. If one shipment has multiple active liquidations, each affected liquidation that displays imported customs uses the full customs amount linked to the shipment, and follow-up exports add a note indicating that the customs belongs to a fractioned/split shipment.
- When editing an existing liquidation, its current shipment/remorque must remain selectable even if the current partner/client filters would normally hide it. If the remorque is lost during form load, customs recomputes as zero and the net edit logic can incorrectly move the customs amount into `Montant rapprochement`.
- In liquidation entry for consignation, remorque filtering is primarily company + final client. The selected partner is the billing counterparty and must not hide a remorque whose final client already matches, because older/imported shipments can have a missing or slightly different partner on the shipment row.
- Current formula:
  - `Montant liquidation = Vente brute - Remise - Frais manuels + TVA récupérable`
  - `Commission partenaire = Montant liquidation × taux`
  - `Net à facturer = Montant liquidation - Commission partenaire - Dédouanement + Montant rapprochement`
- `Remise (%)` can legitimately be `0`. When loading an existing liquidation, the form must preserve stored `0%` values and must not replace them with the default `10%`.
- There is a line type for deductions before commission:
  - `Déduction avant commission`
- In multi-final-client consignation cases, remaining availability is controlled by `colis` logic, not by strict net-weight blocking.

Relevant files:

- [app/qt_ui/dialogs/liquidation_form_dialog.py](app/qt_ui/dialogs/liquidation_form_dialog.py)
- [app/qt_ui/pages/liquidations_page.py](app/qt_ui/pages/liquidations_page.py)
- [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)
- [app/liquidation_pdf.py](app/liquidation_pdf.py)
- [app/exporters.py](app/exporters.py)

Export note:

- The Liquidations tab now has a dedicated `Détail liquidation` Excel export button.
- It exports only the currently visible / filtered liquidation rows.
- The Liquidations tab also has a `Paiement` filter (`Tous` / `Payées` / `Non payées`). It is based on the `transfer_due` amount computed from liquidation-level transfer allocation coverage, not from trailer matching or invoice label text.
- The Liquidations tab has a `Situation` Excel export button. It exports only the currently visible / filtered liquidation rows and is intended for client follow-up, especially unpaid liquidations by client. The workbook separates accounting meanings explicitly: `Net à facturer` remains the liquidation net, `Montant à transférer` is the invoice/transfer target used for due calculation, `Écart liq. / facture` explains any difference between liquidation and invoice target, `Acomptes affectés` shows advance coverage, `Montant transféré` shows the total amount allocated through payments/allocations, `Reste à transférer` is the remaining target after allocated payments, and `Statut paiement` keeps `Payée` / `Partielle` / `Non Payée` wording. The `Détail paiement` column explains allocated advance shares and payment splits so partial cases are readable without opening the DB.
- Coverage views only see active invoices: a deleted invoice never counts.
- In liquidation list/situation calculations, invoice coverage honors source priority. A direct `partner_liquidations.invoice_id` wins over shipment/link-derived invoice coverage for the same liquidation, so a detailed invoice is not added together with a shared/linked invoice when computing `Reste à transférer`.
- Advance-like invoices are not treated as normal `invoices.shipment_id` / `invoice_shipment_links` invoice coverage. A facture avance is detected through active `invoice_advance_allocations`, payments with shipment/liquidation allocations, or advance/acompte notes, and its accounting effect must come from `client_payment_allocations` / `invoice_advance_allocations`.
- The workbook contains:
  - `Synthèse`: one row per liquidation with its identity and all its amounts (discount, manual fees and VAT only when there are some).
  - `Détail`: one row per sale line, with the product, the final client, quantities, weights, unit price and amount. No merged cells and no amounts of the whole liquidation, so its totals are always right.
- The liquidation `Situation` workbook has a sheet `Situation` (amounts) and a sheet `Suivi paiements` (invoice status, gap, advances, payment detail, observation). For split shipments with customs, it shows: `Dédouanement lié à une expédition fractionnée`.
- The liquidation `Situation` workbook compares company payment totals against liquidation-level coverage. Payments recorded for the filtered company/client but not linked to any liquidation coverage are not applied to `Montant transféré`; they are shown separately in the company summary and in a `Paiements non affectés` sheet. This prevents unlinked advance/direct payments from being silently counted against an arbitrary liquidation.
- The liquidation `Situation` workbook now adds one `Synthèse <société>` sheet per exported company. This sheet is the business summary for normal users: chiffre d'affaires / montant liquidation, net à facturer, montant attendu, virements enregistrés, frais, reçu banque, reste global, client-by-client expected/paid/rest amounts, and a final reconciliation for global advances or payments not allocated to a specific client liquidation. This company summary sheet must not freeze the first 15 rows; it should scroll normally.


### 5.4 Several Final Clients for One Shipment

Special consignation mode exists for cases where one shipment / one trailer is sold by the partner to multiple final clients.

Current concept:

- Shipment option: `Plusieurs clients finaux`
- Allowed final clients are stored in `shipment_final_clients`
- The second liquidation is allowed only in this special shipment mode
- Remaining availability is tracked on the shipment side
- Invoice generation for such cases uses liquidation-derived logic, not the original shipment as a single-client transaction

Main files:

- [app/qt_ui/dialogs/shipment_form_dialog.py](app/qt_ui/dialogs/shipment_form_dialog.py)
- [app/qt_ui/dialogs/liquidation_form_dialog.py](app/qt_ui/dialogs/liquidation_form_dialog.py)
- [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)

UI note:

- Liquidation dialog layout should prioritize the sales lines table; `Notes` stays compact and should not create large empty gaps

### 5.5 Factures

Important current rules:

- Invoice ordering in the UI uses natural/alphanumeric sort by `invoice_no`
- Normal invoice description defaults to `Vente de pasteques`
- Advance invoice description defaults to `Avance sur vente de pasteques`
- Advance invoices can use `ff` in quantity for forfaitaire handling
- Advance invoices can exist before linking to remorques / shipments, then be linked later
- Exact manual advance allocation can be stored in `invoice_advance_allocations` for audit; accounting effect must be represented through `client_payment_allocations`.
- Advance invoices may cover multiple remorques. For old existing invoices, keep the invoice total unchanged and reduce only due/status through invoice-level payment allocation.
- For newly generated normal invoices, keep `1 invoice = 1 remorque`: do not create an invoice when the remorque is fully covered by advances; create only a remaining-amount invoice when it is partially covered.
- Rebuilding a generated invoice series should use soft-delete (`active=0`) for old generated invoice records/items/links/attachments, then create fresh active records with gapless numbering.
- One invoice can also aggregate several liquidations of the same trailer if required
- In the invoice dialog, the visible `Client` combo is the operational/final client used to filter shipments/remorques. Choosing `Adressée à partenaire` must not replace that combo with partners; the partner recipient is resolved from the linked liquidation/shipment and stored in `invoice_recipient_id`, while `invoices.client_id` remains the shipment/final client when available.
- Invoice dialog layout should prioritize the `Lignes` table; `Notes` stays compact and must not consume leftover vertical space
- `Notes` is printed on the invoice as its subject (`Objet`).
- `liquidation_options_for_invoice()` no longer offers a liquidation that is already invoiced.
- `get_invoice_due()` = total − direct payments − advances that name the invoice and have no invoice allocation − active allocations, never below 0.
- The status is recomputed only when the invoice has payments, so a status set by hand is respected.

Main files:

- [app/qt_ui/dialogs/invoice_form_dialog.py](app/qt_ui/dialogs/invoice_form_dialog.py)
- [app/qt_ui/pages/invoices_page.py](app/qt_ui/pages/invoices_page.py)
- [app/invoice_template_export.py](app/invoice_template_export.py)
- [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)

Export of an invoice (Excel and PDF):

- Templates are data, not code: `templates/<name>.xlsx` plus `templates/<name>.json` (cells, lines, total, logo place, companies it belongs to). See [templates/README.md](templates/README.md) before adding or changing one. A template in `<user data folder>\templates` replaces the one of the program with the same `code`.
- Choice (`template_for_company()`): the template chosen in the company record unless it carries the letterhead of another company, then the template that carries this company's name or tax number, then `STANDARD`, filled from the company record. A company is **never** printed with the letterhead or the bank details of another one.
- Strict rules kept from the start: write values, not formulas; the designation is always the one of the template; trailer centred; unit price with 3 decimals, amounts with 2, whole quantities; city and country on one line; keep the styling of the template.
- With Microsoft Excel the PDF is the workbook itself. Without it, the workbook is filled by openpyxl, the PDF is drawn by `pdf_generator.write_invoice_pdf()`, and the user is told that the layout is simplified (`ExportedInvoice.without_excel`).
- Excel COM: text cells get the `@` format first (a trailer such as `1905-07` would become a date), number formats are set with language 1033 (a French Excel refuses them otherwise), and only the Excel started by `ExcelSession` is closed.

### 5.6 Paiements

Important current rules:

- `Paiement multiple / acompte` can be linked either to invoices or directly to remorques through `client_payment_allocations.shipment_id`.
- The payer can be a normal client or a partner; saving payments must resolve both client and partner records from the `clients` table.
- A remorque can receive a transfer before customs/invoice debt exists. If checked shipment rows have no computed due amount, the payment dialog must preserve the manually entered transfer amount and distribute it across the checked remorques instead of resetting the amount to zero.
- A payment in another currency than the invoice or the shipment it pays is refused.
- Payment types include:
  - single invoice payment
  - multiple/acompte payment
  - non-assigned incoming transfer
- In `multiple/acompte`, checking invoice/shipment rows now auto-seeds their allocation amount from the current remaining due when available, and synchronizes `Montant transfert` from the checked allocation total
- The payment dialog uses only two party fields for grouped payments: `Payeur` first, then `Client`. `Payeur` is a type selector only (`Client` / `Partenaire`), not a list of names. If `Payeur=Client`, the `Client` list shows normal clients only and is the payer. If `Payeur=Partenaire`, the `Client` list shows clients plus partners and is optional: selecting a normal client only filters consignation ventilation rows by final client, selecting a partner fixes the partner payer, and leaving it blank allows one partner transfer to cover multiple clients; on save the partner payer is inferred from the selected invoices/remorques when unique.
- `Ventilation par camion` in the payment dialog shows the shipments/remorques with a remaining due amount, and those without any debt yet (`no_debt_yet`). When editing an existing payment, its already-linked shipment allocations are added back to the displayed due so the linked row remains editable even if it became fully paid.
- A payment can later be re-opened and re-assigned
- Fully paid invoice status is synchronized automatically
- Tolerance exists for small gaps when marking invoice as paid
- Small invoices must not be marked as `Payée` only because their total is below tolerance; a real payment or a truly negligible remaining due is required
- Payment filter logic must distinguish real payment rows from attachments
- `Paiement multiple / acompte` must not silently keep a large unallocated remainder. If the transfer amount exceeds the checked invoice/shipment ventilation by more than the tolerance, saving is rejected; use `Virement non affecté` for money intentionally left to attach later.
- In `Paiement multiple / acompte`, if the user manually lowers `Montant transfert` after checking a remorque/invoice whose due amount is higher, the checked allocation is capped/proportionally reduced to the real transfer amount before save. This prevents a partial transfer from marking the liquidation as fully paid.
- `Reçu banque` is stored in `payments.received_bank` and is manually editable. New/edit forms still auto-fill it from `Montant transfert - Frais virement` while the value is zero or still equal to the previous automatic value.
- Payments page top filters intentionally separate `Payeur` and `Client`: `Payeur` filters the party that sent the transfer (`payments.client_id` / invoice payer fallback), while `Client` filters the shipment/final client resolved first from liquidation links (`partner_liquidations.client_id`, including allocation/link `liquidation_id`) and then from direct invoice shipment, `invoice_shipment_links`, and `client_payment_allocations`. This lets a user select a final client and see paid/partially paid remorques even when the transfer was sent by a partner.
- The regular Payments Excel export distinguishes `Payeur` (the party that sent the transfer, from `payments.client_id`) from `Client` (the client attached to the linked shipment/remorque, resolved through invoice/shipment allocations). Export rows are sorted by company first so each company block stays together.
- `save_payment()` is atomic: the payment row, its invoice/shipment allocations, and invoice-status synchronization are committed together or rolled back together.
- `save_invoice()` is atomic: invoice header, items, shipment links, and liquidation links cannot be partially persisted.
- `save_shipment()` is atomic: the shipment row, extended fields, final-client links, and derived write operations inside the save path are committed together or rolled back together.
- Do not reintroduce unconditional `commit()` inside `DB.exec()`. Explicit `BEGIN`/`COMMIT`/`ROLLBACK` calls and nested `DB.transaction()` blocks depend on `_tx_depth`, `conn.in_transaction`, and SQLite `SAVEPOINT`s.

Main files:

- [app/qt_ui/dialogs/payment_form_dialog.py](app/qt_ui/dialogs/payment_form_dialog.py)
- [app/qt_ui/pages/payments_page.py](app/qt_ui/pages/payments_page.py)
- [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)

### 5.7 Dettes clients

Debt logic is not identical to dashboard totals.

Important distinction:

- Dashboard totals are global sums
- Client debt page is row-based and uses debt-affectation logic
- Consignation debt belongs to the partner, not to the final direct customer
- Direct sales debt belongs to the customer
- When a shipment has both a shared advance invoice and its final detailed invoice, client debts must prefer the detailed invoice carrying an invoice item for that shipment. Otherwise payments ventilated on the detailed invoices are hidden by the shared advance invoice.
- Client debt due/status applies the same small-payment tolerance used by invoice status sync: a real payment with remaining gap up to about 3 EUR is displayed as settled.
- Coverage analysis is now normalized at `partner_liquidations.id` level; `shipment_id` is only a secondary locator and `trailer_no/remorque` is display-only.
- Main SQL coverage views are:
  - `v_liquidation_invoice_coverage`
  - `v_liquidation_advance_coverage`
  - `v_liquidation_payment_coverage`
  - `v_liquidation_manual_review`
- `invoice_shipment_links`, `invoice_advance_allocations`, and `client_payment_allocations` now support nullable `liquidation_id` for explicit liquidation-level linking.
- Backfill assigns `liquidation_id` only when a shipment has exactly one active liquidation. Multi-liquidation shipments stay unresolved and must be reviewed manually instead of being guessed from `remorque`.
- `Repository.debt_records()` is a thin wrapper that simply returns `self._debt_records_liquidation_coverage(...)`. The liquidation-coverage implementation is the single source of truth for client debts. (A large legacy shipment/invoice-based SQL block that used to follow the `return` inside `debt_records` was unreachable dead code and has been removed on 2026-05-30. Do not reintroduce a second debt query; extend `_debt_records_liquidation_coverage` instead.)

Main files:

- [app/qt_ui/pages/debts_page.py](app/qt_ui/pages/debts_page.py)
- [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)

### 5.8 Dettes transporteurs

- One row of `carrier_debts` per shipment, with advances, route fees, transfer fees and extra payments. `carrier_debt_record_by_shipment()` reads them, `save_carrier_debt()` replaces them in one transaction.
- An advance without a date keeps no date: the window only proposes today's date for a new amount.
- `closed_flag=1` gives the status `Clôturé`, whatever the amounts are.

## 6. Dashboard Logic

Main dashboard page:

- [app/qt_ui/pages/dashboard_page.py](app/qt_ui/pages/dashboard_page.py)

Current cards:

- Company shipment-count cards
- Amount cards such as:
  - `Total liquidation`
  - `Net à encaisser`
  - `Commission partenaire`
  - `Virements enregistrés`
  - `Reste à encaisser` (`metric_remaining_to_collect`)

Important:

- Dashboard uses global summaries, not row-level debt logic. Every amount card gives one total per currency.
- The `Virements enregistrés` dashboard card sums entered transfer/payment amounts from `payments.amount`; it is not a bank-reconciled received-bank total.
- `Dernières expéditions` and `Dernières factures` must be descending, meaning newest first.
- Dashboard metric-card heights are locked from `sizeHint()` and the card-grid row count, never from the current rendered widget height. Hidden-page refreshes/search navigation can temporarily stretch Qt widgets; do not reintroduce `card.height()` as a source for fixed dashboard card heights.
- Shipment writes (`create/edit/receive/delete`) refresh the dashboard page immediately because company-count cards are independent from the shipment page table refresh. Navigation to pages that do not support the global search field must still call `refresh()` while a sidebar search is active.

## 7. Attachments and Merged Export

Attachment system:

- Main widget:
  - [app/qt_ui/widgets/attachments.py](app/qt_ui/widgets/attachments.py)
- All entities use the same `attachments` table with `entity_type`
- Customs clearance attachments use `Facture douane` as the single standard document type for customs invoices/proofs. Legacy customs attachment types `DAU` and `Recu/Reçu` are migrated to `FACTURE_DOUANE` during DB migration and are no longer shown as selectable customs attachment types.
- Generic attachment export now offers only:
  - selected row(s)
  - all rows
- Do not reintroduce the old `visible rows` source mode
- `archive_attachment_file()` keeps one file per type for a shipment (a second CMR replaces the first) and several numbered files for the other records. The old file is given up only after the new one is stored.

Merged export page:

- [app/qt_ui/pages/attachment_merge_page.py](app/qt_ui/pages/attachment_merge_page.py)

Important current behavior:

- The page is shipment / trailer based, not invoice-only based. Its rows come from `Repository.merge_candidates()`
- It shows trailers even if there is no invoice
- It also shows standalone advance invoices (no shipment link yet) as selectable rows, so they can export their invoice PDF and linked payment proof/transfer receipt before later shipment linkage
- `Tout cocher` / `Tout décocher` must update row check states in place; do not rebuild or requery the whole table for bulk selection changes
- It can merge:
  - shipment attachments
  - customs docs
  - liquidation docs
  - invoice PDF
  - payment docs
- The user chooses the groups of documents, their order, and one PDF for everything or one file per line

Merged export engine:

- [app/attachment_bundle_export.py](app/attachment_bundle_export.py)
- Entries are `{'kind': 'shipment' | 'invoice', 'id': n}`. Documents are followed by id (`customs_ids_for_shipment()`, liquidation and payment links), **never by trailer text**: two shipments can use the same trailer.
- `BundleResult` gives the files created, the documents used, the warnings and whether the user cancelled. A document that cannot be read is a warning, not a failure.

## 8. Search, Filters, Export

Global sidebar search is injected into pages and should refresh pages when cleared.

- `BasePage.search_pages()` gives the pages the search applies to; a page with tabs (`_TabbedPage`) searches every tab and opens one that has results.
- When `DataPage.repository_search` is true the repository does the search, in more fields than the visible columns, and the table must show everything it returns. Do not filter these rows a second time in the proxy model.
- Filters are live: their entries are read again at every refresh and on a change of language, and a still-valid choice is kept.

Common table/export behavior is centralized in:

- [app/qt_ui/pages/data_page.py](app/qt_ui/pages/data_page.py)
- [app/exporters.py](app/exporters.py)

Important for shipments page:

- Excel export should export the currently visible rows after filters
- A dedicated `Etat dossiers` Excel export button now exists for shipment document follow-up
- That status export must use the active shipment filters/search already applied in the page
- A dedicated `Situation` Excel export button exists in the shipments tab. It exports only the currently visible / filtered shipment rows and produces a financial situation workbook with: shipment date, company, client, trailer, montant liquidation, montant dedouanement, commission, net a facturer, invoice number, and invoice status.
- The shipments list no longer exposes a `Fiche` button/context action
- The shipments grid no longer shows the old `Liquidation` yes/no column
- Shipment document filter is not attachment-name based anymore
- It must distinguish:
  - shipment attachments
  - customs row existence
  - liquidation row existence
  - invoice row existence
  - payment row existence
- The shipment status export should expose at least:
  - dossier status (`Complet` / `Incomplet`)
  - liquidation yes/no
  - `Facture douane` yes/no
  - client invoice yes/no
  - payment / transfer row yes/no
  - invoice yes/no
  - payment / transfer row yes/no

Important current Excel export behavior:

- `app/report_palette.py` holds the colours of the documents, the same whatever the colours of the interface. `app/excel_report.py` decides how every workbook looks (`Report`, `Sheet`, `Column`, `Sum`); `app/exporters.py` only says what each report contains. Never style a cell in `exporters.py`
- Every sheet: rows 1-4 are the title band (title, filters, labels, key figures), row 6 the headings, data from row 7. One long table is frozen and filtered below its headings (`keep_headings`); the company summaries scroll normally
- `Column(kind)` gives the format: dates and amounts must stay real dates and numbers. Totals are `SUBTOTAL(109, ...)`, so they follow the filter; with several currencies there is one `SUMIF` total per currency
- `Report.save` writes the result beside each formula, because phones and the protected view do not calculate. Write formulas only through `Sheet.formula(...)` or a `(formula, result)` value
- `app/partner_view.py` holds the season of a partner across the companies: `partner_season()` returns a `Season` (trailers, advances to the companies, money of the clients on no sale), and `WINDOWS` / `STATEMENTS` describe the tabs, the PDF and the Excel report. The partner of a trailer is the one of its liquidation; without a liquidation, the one of the shipment. A shipment with several liquidations shares its weight in proportion to their sales. The money with the clients is in `partner_operations` (RECEIPT, REFUND, CUSTOMS): an operation with a trailer stays on it, the money without a trailer pays the oldest sales. The money to the companies is in `payments`, never in `partner_operations`: `pay_company_as_partner()` saves what is above the debt of the trailer as an advance. The SQL takes no parameter and uses no window function, because the private Android application runs it too.
- `app/client_account.py` holds the accounts of the clients (`client_accounts`), used by the aged balance and by the statement PDF. Balance = expected on all the trailers − everything received; `to_deduct` is what was received but not taken off an open trailer. It must always equal the payments of the page Paiements
- `debt_records` and `liquidation_records` must use the same rule for the invoice of a liquidation (best `source_priority` only), otherwise a debt is counted twice
- `arrival_weight` is the net weight of the shipment, not a weight after a loss: never report a "loss" from it
- Average prices leave out the sale lines without a weight
- No merged cells in the tables: they would break sorting and filtering. Only the key figures of the band are merged
- PDF documents share `letterhead`, `figures`, `pairs` and `table` of `app/pdf_generator.py`
- Exported Excel files should auto-open after successful export from the Qt pages
- `DataPage._save_excel(title, suggested, write)` asks for the file, lets `write` create the report and opens it; `_ask_export_file()` is used for the other formats. Reports are saved through `exporters._save()`, so a report still open in Excel never makes the export fail
- Reports and PDF documents are in French; only a list export follows the language of the interface (title, headings, right to left in Arabic)
- Payments accounting report: the proposed entry credits `411` when the payment has an invoice number, `4191` otherwise
- Suggested export filenames should be human-readable, use spaces instead of `_` / `-`, start cleanly, and reflect active filters when possible
- The payments accounting workbook has the sheets `Virements`, `Lettrage`, `Écritures` and `Par mois`; the entries are one continuous table, three lines per payment (two without fees)

## 9. Updates and Datapacks

Manifests:

- [manifest.json](manifest.json) — public: GitHub repository, no address, no token
- `manifest.private.json` — ignored by git, read **instead of** the public one when it exists: addresses, token, `contact`. Both have the same `app.version`

Sources of a new program:

- The releases of `github_repository` (`github_program_info()`): tag `v<version>`, asset `Oudex_Setup_<version>.exe`, and the SHA-256 that GitHub gives. Without it nothing is offered. No token is ever sent.
- The update manifest at `update_manifest_url`. Packs of data only come from there.
- The newest program is offered; the manifest wins when both have the same version. Only `https` addresses are opened.
- **The manifest on the server is shared with Oudex Flow and is read by 4.4.2.** Change only its `app` entry (`tools/make_release.py` does), and never add `require_signature` or `signer_*`: the installers are not signed and 4.4.2 would refuse them.

Updater service:

- [app/qt_ui/services/updater.py](app/qt_ui/services/updater.py)
- [app/qt_ui/dialogs/update_center_dialog.py](app/qt_ui/dialogs/update_center_dialog.py)

Supported update/data package types:

- Full program installer
- `DB + pièces`
- `DB Only`
- `DB + pièces 7 jours`

Configuration:

- Without `update_manifest_url` and `github_repository`, `check_updates()` answers `not_configured` and the window says so. A source that fails is an error only when the other one has nothing to offer.
- `check_updates()` raises `TimeoutError` when the server cannot be reached and `ValueError` when its answer is not a manifest.
- Which data packs are offered (`effective_local_versions()`): all of them to an empty database that never received one (new installation, factory reset), only newer ones to the others. The versions received are in `settings` (`data_*_version_applied`): keep them when a database is emptied for a new season, otherwise the packs of the old season are offered again. 4.6.0 and older look only at the tables, so take the old packs out of the server manifest as well.
- A download is checked against `sha256` when the manifest gives one, and then against the signature rules. The applied version is recorded only after the import, or by the new program itself at its first start.

Restore and import (`DB.restore_db()`, `DB.import_datapack()`):

- The source is unpacked beside the database, checked (SQLite signature, integrity, expected tables), a safety copy `avant_import_*.db` is written in the backup folder, and only then the files are exchanged. Any failure puts the previous database back.
- They return `{'safety_copy', 'failed_attachments'}`: always show both to the user.
- Backups and packs are written under a temporary name and renamed when they are complete.

Important datapack rule:

- Weekly pack must not delete old local attachments.
- It only adds recent files and replaces same-name corrected files if needed.
- Remote `manifest.json` files may be saved by Google/Windows editors with a UTF-8 BOM. `updater.fetch_json()` and `local_manifest_info()` must read manifests with `utf-8-sig`; otherwise update checks fail with `Unexpected UTF-8 BOM`.
- During update apply/import, progress past `95%` now represents real restore work.
- DataPack restore must stream the database and archive members directly from the zip to their final destination; do not reintroduce full `extractall()` + second-copy logic, because it makes weak machines much slower and freezes the UI.
- DataPack detection must not rely on the filename extension only. Restore/import paths detect ZIP packs by the `PK` signature and accept raw database files only when they start with `SQLite format 3`; this prevents an extensionless downloaded `.tmpack` from being copied over the live `trade_manager.db`.
- Startup DB open has a defensive recovery path for the same failure mode: if the active `trade_manager.db` is actually a DataPack ZIP, the inner SQLite DB is extracted, validated, and installed while the bad ZIP is preserved as `trade_manager.db.was_tmpack_<timestamp>.tmpack`.
- Full DataPack manifests count the archive files actually written to the package; `archived_attachments_in_pack` must not remain `0` when archive members are present.
- `DB.close()` checkpoints WAL, closes the active cursor, and then closes the connection so temporary/imported databases are not left locked on Windows.
- Downloaded installers can optionally require Authenticode verification on Windows via manifest fields such as `require_signature`, `signer_subject_contains`, and `signer_thumbprint`.

Settings factory reset:

- `DB.factory_reset()` deletes the active database file plus `-wal` / `-shm` sidecars, clears the managed attachment archive folder, then recreates schema + minimal reference seed from code.
- It must not copy `storage/trade_manager.db` or another bundled seed DB, because those files can contain real/demo data and the expected result is a genuinely new program state.

## 10. Telemetry

App telemetry service:

- [app/qt_ui/services/telemetry.py](app/qt_ui/services/telemetry.py)

Google Apps Script receiver:

- [docs/google_apps_script_device_telemetry.gs](docs/google_apps_script_device_telemetry.gs)

Telemetry tracks:

- device / machine
- app version
- database package info
- open / close / update events

Important runtime notes:

- `manifest.json` must be bundled with the installed app, not only kept in the repository root
- Without an `https` webhook in the manifest, tracking is off and its button is hidden from the settings (`is_configurable()`). The public repository carries no webhook, no token and no address of an update server
- Telemetry reads local bundled manifest config first; remote manifest is only a fallback
- A local user override file in the active per-user data folder can explicitly disable device telemetry/version tracking from the Settings page; legacy copies beside the app folder are read only as fallback
- Disabling telemetry clears pending queued events from the active `telemetry_state.json`; an already-running send/flush rechecks the user choice and cannot recreate the queue afterward.
- Failed async telemetry sends must be queued in `telemetry_state.json` and retried later instead of being dropped
- Telemetry state writes are atomic and protected by an in-process lock. Pending flush and live sends must never overwrite each other's state or resurrect an event that was already delivered.
- Every event carries a deterministic `event_id`; both the local pending queue and the Apps Script receiver use it to make retries idempotent. The pending queue keeps up to 200 distinct events.
- The POST timeout is 25 seconds. The Apps Script receiver must keep its hot path lightweight: it writes one line of the history and the few lines of `Appareils`, never the whole history again.
- Telemetry POST responses are validated. If Apps Script returns `{ok:false}` or an HTML page instead of JSON, the failure is written to `telemetry_state.json` as `last_error` / `last_error_at` and logged to `errors.log`.
- The private build manifest must keep telemetry enabled with the real Apps Script webhook/token; a sanitized manifest with redacted telemetry values will not send device tracking events from installed builds
- The workbook: `Historique` (Oudex) and `Oudex Flow` hold the events by the time they happened, because a closing arrives at the next start only; heartbeats are not written there. `Appareils` is calculated again from both after each event; only its column `Remarque` is written by hand, and it is kept. The state is a formula, so it is right on the days without any event.
- `convertOldWorkbook_()` converts a workbook of the version before 4.6.1 at the first event, and hides the old sheets under `Archive …`.
- Reading (`{"read_key": …}` by POST) needs `READ_KEY`, which is not the token: every installed program knows the token. The real values are in `docs/google_apps_script_device_telemetry.private.gs`, otherwise the same file.
- `tests/tracking_script.js` runs the script with an imitation of Google Sheets (`tests/test_tracking_script.py`, needs Node.js). After a change, deploy a **new version of the existing deployment**: its address must stay the same.

## 11. User Guide, Video Playlist, External Resources

User guides, one PDF per language in `docs/`: `Oudex_User_Guide_EN.pdf`, `_FR.pdf`, `_AR.pdf` (`USER_GUIDES` in `app/branding.py`).

- Texts: `docs/guide/en.md`, `fr.md`, `ar.md`; look: `docs/guide/guide.css`. The three texts have the same chapters, figures and tables: `tests/test_user_guides.py` compares them.
- A label of the program is written `[[translation_key]]`, never typed by hand, so the guide always uses the words on the screen. The other marks are explained at the top of `tools/make_user_guides.py`.
- `python tools/make_user_guides.py` takes the pictures in each language with invented data (`tools/guide_pictures.py`) and prints the three PDFs. Run it after a change of a window, of a text or of the version, and look at the pages. `en` alone makes one language; `--pictures FOLDER` keeps the pictures.
- A mark on a picture is the place of a real widget, given in `tools/guide_pictures.py`; the text must explain as many marks.

Pictures of the README: `python tools/make_screenshots.py`. They show invented data and use the public manifest: a picture made with `manifest.private.json` shows the private contact. Never publish a picture made with real data, and look at each one first.

Contact and videos at the bottom of the sidebar: `contact` (`page`, `email`, `videos`) of the private manifest. Without it the author's name leads to the GitHub page and there is no video button.

Former helpers, private: they read the live database and `pics/` is not published:

- [pics/capture_oudex_curated.py](pics/capture_oudex_curated.py) captures a short fullscreen set of the main pages plus key data-entry/settings dialogs into `pics/screenshots_curated`
- [pics/capture_oudex_pics.py](pics/capture_oudex_pics.py) captures the larger detailed screenshot set

Guide opening logic:

- `_resolve_user_guide_path()` in [app/qt_ui/main_window.py](app/qt_ui/main_window.py) opens the guide of the current language; Spanish, which has none, gets the English one

Bundled in `_internal/docs` by `build_installer.ps1`.

## 12. Installer / Build

- Build script:
  - [build_installer.ps1](build_installer.ps1)
- Inno Setup script:
  - [Oudex.iss](Oudex.iss)
- Validation helper:
  - [validate_qt_migration.py](validate_qt_migration.py)

Important version source:

- Root `manifest.json` `app.version` is the authoritative build version
- `build_installer.ps1` writes the same version into `app/version.py` and `Oudex.iss` before building
- The build script prints the manifest path and version at startup; if an installer has the wrong version, verify that the script was run from the intended project root and not from a copied manifest/script
- Generated `app/version.py` and patched `Oudex.iss` are written as UTF-8 without BOM to avoid tooling issues
- `Oudex.iss` intentionally keeps the historical `AppId` stable for OTA/in-place upgrades and deletes old visible `TradeManagerPro` executables/shortcuts during the rename transition
- `Oudex.iss` keeps the Windows visible install/uninstall name as `Oudex` only (`AppVerName` / `UninstallDisplayName`), while `AppVersion` and the installer filename still carry the real version for update logic
- Final validated release artifacts are placed in `N:\release`; temporary PyInstaller/Inno outputs (`build`, `dist`, `installer_out`, and generated `.spec` files) are removed after the installer is verified.
- `python tools/make_release.py` makes the whole release in `release/<version>`: a public part for GitHub and, when `manifest.private.json` exists, an internal part with the manifest for the update server. It stops when a public file holds a private value.
- With `manifest.private.json` the installer is internal: `Oudex_Setup_<version>_interne.exe`, built with `/DInternal`. Never publish it.
- `Oudex.iss` renames `_internal` to `_internal.previous` before copying, gives it back if the installation fails or is cancelled, and keeps `storage`, `telemetry_settings.json`, `manifest.private.json` and the company templates.
- `tools/make_notices.py` writes `THIRD_PARTY_NOTICES.md` from the installed libraries. Run it with the Python that builds.
- The clean source ZIP is assembled from an explicit source/build whitelist. It must exclude local databases and backups, attachment archives, caches, compiled bytecode, and temporary build outputs.

## 13. Where To Edit Common Requests

### Add / change a page-level filter or action bar button

- First look at:
  - [app/qt_ui/pages/data_page.py](app/qt_ui/pages/data_page.py) — base layout for filter row, action bar, `add_combo_filter()`, `add_action_button()`, `finalize_action_bar()`
  - then the specific page file (e.g. `shipments_page.py` for document filter group)

### Change UI styling / theme

- Edit:
  - [app/qt_ui/theme.py](app/qt_ui/theme.py) — single central Qt stylesheet (colors, fonts, button sizes, filter buttons, cards, tables, etc.)
  - Size/height overrides set in Python code must also be updated to stay consistent with the stylesheet

Colours of the interface:

- [app/qt_ui/palettes.py](app/qt_ui/palettes.py) holds the four sets: `night` (default), `rind`, `morning` (light) and `classic` (until 4.7). The user chooses in *Paramètres*; the choice is kept in `QSettings('Oudex', 'Oudex')`, key `ui/palette`, and `manager().paletteChanged` tells the open windows
- Never write a colour in a page or a dialog. In the style sheet use the names at the top of `build_stylesheet()`; for one widget use `palettes.paint(widget, 'color:@muted@;')`, which follows the choice; in a drawing or an HTML text read `palettes.current()` each time
- A new colour is a field of `Palette` with a value in each set. `tests/test_palettes.py` checks the contrast of the texts (4.5 at least; `classic` is kept as it was)
- Amounts (`#MetricValue`, `#MetricValueCompact`, `#SummaryValue`) always use `value`, never the accent
- The Fluent theme stays dark with every set, `morning` included: the style sheet gives all the visible colours
- The documents do not follow the choice: `app/report_palette.py`
- The Android application of the owner has the same four sets (`Ui.java`)

Icon and pictures of the brand:

- `brand/logo.png` is the source. `python tools/make_brand.py` makes `Oudex.ico`, `docs/logo.png`, `app/qt_ui/assets/mark.png` (the panda beside the name, in `_AppIdentity`), `docs/banner.png`, the pictures of the installer and `brand/social-preview.png` (chosen by hand in the settings of the GitHub repository)

App title display note (Fluent window only):

- `_align_window_title()` hides the title and the icon of the Fluent title bar: the sidebar already shows the product name. `setWindowTitle()` is still needed for the Windows taskbar.
- `_install_sidebar_save_button` applies `margin-top: 50px` to the navigation panel's `vBoxLayout` to compensate for the hidden hamburger button slot.
- Do **not** attempt to embed a custom title label inside the `navigationInterface` — it ends up overlapping the Fluent titleBar chrome.

Reference page tabs:

- `ReferenceOuterTabs` styles the first-level tabs in `Référentiels`
- `ReferenceInnerTabs` styles the second-level tabs inside `Listes / Configurations`
- Outer tabs intentionally follow the same visual language as toolbar action buttons
- Inner tabs intentionally follow the same compact visual language as filter/document buttons
- Long tab titles use elide + tooltip instead of forcing oversized tab widths
- If tab visuals are adjusted again, prefer these targeted selectors instead of changing the global `QTabBar::tab` rules for the whole app

Style sheets:

- `build_stylesheet()` depends on the language: from right to left it uses the Arabic typeface, scales the sizes, removes letter spacing (it cuts joined letters) and exchanges left and right margins, paddings and borders.
- Qt restyles every child at each `setStyleSheet()`, even with the same text. Use `compat.set_style(target, css)`, which does nothing when the text has not changed.

### Add a field to a window

- Use the helpers of [app/qt_ui/dialogs/common.py](app/qt_ui/dialogs/common.py), never the bare Qt widgets: `line()`, `combo()` / `NoWheelComboBox`, `StatusComboBox` (translated on screen, French in the data), `date_edit()`, `money_spin()`, `select_text()`, `stretch_column()`. They read numbers in every usual form, keep archived values, do not let a long entry widen the window, and are aligned for the language.

### Delayed calls

- Always `QTimer.singleShot(ms, owner, method)`, with the widget that owns the method. Without the owner, a call can reach a window that has been deleted, and the program ends without a message.

### Change form wheel / accidental input behavior

- Edit:
  - [app/qt_ui/dialogs/common.py](app/qt_ui/dialogs/common.py)
  - [app/qt_ui/dialogs/shipment_form_dialog.py](app/qt_ui/dialogs/shipment_form_dialog.py)

Important:

- In form dialogs, mouse-wheel over `QComboBox`, `QDateEdit`, and other `QAbstractSpinBox` fields is intentionally redirected to the dialog scroll area unless the combo popup is open.
- `ShipmentFormDialog` is a direct `QDialog`, so it keeps the same wheel-guard behavior locally instead of inheriting it from `FormDialog`.
- This prevents accidental value changes while the user is only trying to scroll through the form.

### Add or change a translated string

- Edit:
  - [app/qt_ui/i18n.py](app/qt_ui/i18n.py) — all `tr()` keys and language files

Important encoding rule:

- Arabic strings and accented French/Spanish strings must use Unicode escape sequences (`\u00e9`, `\u0627`, etc.) instead of raw multibyte characters to avoid `????` corruption when the file is resaved by different editors or agents.
- Every new `tr()` key used in Python must have an entry in all four language blocks (`fr`, `en`, `es`, `ar`). If a key is missing, `tr()` falls back to the French value, or to the raw key name—which is what the user sees.
- Recent UI translation fixes are intentionally kept as final `TRANSLATIONS[...].update(...)` overrides near the end of `i18n.py`; later overrides win over older mojibake entries without requiring a risky full rewrite of the file.
- Sources must not contain wrongly decoded text (an accented letter turned into two others, or into U+FFFD). `tests/test_language.py` checks it, together with the four languages, their placeholders and the keys used by the code.
- Status-like table values (`status`, `status_label`, `invoice_status`, `payment_status`, `statut`) are translated only at display time through `RecordTableModel` + `tr_text()`. Keep database/filter values raw so business logic and saved reference data are not changed.
- `FilterMenuButton` keeps raw filter values internally but displays translated labels from `tr_text()`. This is required for filters such as `Tous/Avec/Sans` and status filters to remain functional while showing translated UI text.

### Arabic and right-to-left

- Typeface: `ARABIC_FONTS` in `i18n.py`, in order of preference; the first one installed is used. They are Microsoft fonts: use them when present, never bundle them.
- Latin names, amounts, dates and references inside a right-to-left text must go through `mixed_text()`; otherwise `13 200.00` is shown as `200.00 13`. `MixedTextDelegate` does it in tables and lists.
- `tr()` puts each value it inserts in a right-to-left text between U+2068 and U+2069 (`isolated()`), so that an amount, a version or a path keeps its order.
- Text fields and labels are aligned with `text_side()`: Qt keeps Latin text on the left even in a right-to-left window.
- Check every new window in Arabic, and at 1366×768.

### Change business calculation

- First look at:
  - [app/qt_ui/services/repositories.py](app/qt_ui/services/repositories.py)
- Then inspect the relevant dialog/page for UI recalculation

### Change DB structure or add migration

- Edit:
  - [app/db.py](app/db.py)

### Change invoice export

- A cell, a text or a new company: only `templates/` ([templates/README.md](templates/README.md))
- What is printed: [app/invoice_data.py](app/invoice_data.py)
- How it is written: [app/invoice_template_export.py](app/invoice_template_export.py)
- PDF without Excel: [app/pdf_generator.py](app/pdf_generator.py)

### Change liquidation PDF / display

- Edit:
  - [app/liquidation_pdf.py](app/liquidation_pdf.py)
  - [app/qt_ui/widgets/detail_dialog.py](app/qt_ui/widgets/detail_dialog.py)

### Change update behavior

- Edit:
  - [app/qt_ui/services/updater.py](app/qt_ui/services/updater.py)
  - [app/qt_ui/dialogs/update_center_dialog.py](app/qt_ui/dialogs/update_center_dialog.py)
  - [manifest.json](manifest.json) and `manifest.private.json`
- Then run `tests/test_updates.py` and `tests/test_release.py`. Every installed 4.4.2 must still be able to update.

### Open a file received from outside

- Use `compat.open_attachment()`: it refuses programs. Never call `QDesktopServices.openUrl` on an attachment.

## 14. Recommended AI Navigation Strategy

Root agent entry files:

- [AGENTS.md](AGENTS.md) — generic agent entry point for tools that auto-discover `AGENTS.md`
- [CLAUDE.md](CLAUDE.md) — lightweight entry point for Claude-style sessions
- [PROJECT_MAP.md](PROJECT_MAP.md) — detailed architecture and business-logic map

For any AI assistant:

1. Read this file first.
2. Identify the module concerned:
   - shipments
   - customs
   - liquidations
   - invoices
   - payments
   - debts
   - dashboard
   - updates
   - attachment export
3. Open the matching page/dialog file.
4. Open `repositories.py` for the real data/query logic.
5. Open `db.py` only if schema/migration/storage is involved.
6. Avoid scanning unrelated files first.
7. After finishing the task, come back here and update the relevant section if the logic or file map changed.

## 15. Current Operational Notes

- Active version in code:
  - see [app/version.py](app/version.py)
- Main runtime is Qt only
- Database is SQLite
- The codebase is business-rule heavy in `repositories.py`
- Many UI issues are caused by page/filter logic, not by DB schema
- All visual styling is centralised in `theme.py`; Python-side `setFixedHeight` / `setFixedWidth` calls must be kept in sync with CSS min/max values in that file
- All user-visible strings go through `tr()` from `i18n.py`; never hardcode display text directly

### 15.1 Unified Toolbar Sizing Standard

All toolbar buttons, filter buttons, dropdowns, and inputs follow a unified sizing system.
Breaking this causes the exact visual disorder this standard was created to prevent.

| Element | Height | Min-width | Style Policy | Spacing |
|---------|--------|-----------|--------------|---------|
| Action buttons (`Nouveau`, `Modifier`, etc.) | 32px | 100px | Preferred / auto scales | 8px |
| Utility buttons (`Fiche`, `Excel`, `Pièces`) | 32px | 100px | Preferred / auto scales | 8px |
| Filter buttons (`FilterButton`) | 32px | 120px+ | Preferred / auto scales | 8px |
| DocFilter buttons (inside `DocFilterGroup`) | 32px | 80px+ | Preferred / auto scales | 8px |
| QComboBox | 32px min | — | — | — |
| QLineEdit / inputs | 32px min | — | — | — |

Key rules:
- Never use `setFixedHeight(30)` or `setFixedHeight(28)` for toolbar controls — always `32`
- Do NOT use rigid width constraints like `setMaximumWidth(112)`. Set a baseline `setMinimumWidth` and let the layout container flow naturally.
- All toolbar/filter layout spacing must be `8px` with consistent padding.
- The `DocFilterGroup` border was removed to avoid optical misalignment—do not add enclosing borders to groups in the top bar.

Files that enforce this:
- [app/qt_ui/pages/data_page.py](app/qt_ui/pages/data_page.py) — Python-side sizing
- [app/qt_ui/pages/shipments_page.py](app/qt_ui/pages/shipments_page.py) — shipment-specific overrides
- [app/qt_ui/theme.py](app/qt_ui/theme.py) — CSS min/max-height/width values

---

If you are an AI coding assistant, this file is the preferred entry map.
Start here, then open only the files relevant to the current task.


## 16. Tests and Automation

Run with:

- `python -m unittest discover -s tests -v`

What each module covers:

- `test_business_rules.py` — deletion rules, currencies, statuses, dues, customs links, references, carrier debts
- `test_dialogs.py` — every entry window: opened and saved unchanged, archived values, typed numbers, allocations
- `test_document_export.py` — merged export, liquidation PDF, attachments, Excel reports
- `test_invoice_export.py` — templates, choice of the template, printed values, with and without Excel
- `test_language.py` — the four languages, Arabic style and right-to-left lists
- `test_main_window.py` — pages, search, `F5`, start and end of the program, unexpected errors
- `test_restore_safety.py` — restore, packs, backups, damaged files
- `test_pages.py` — lists, reference windows, settings, attachments
- `test_updates.py` — update server, GitHub releases, downloads, update centre, background tasks
- `test_user_guides.py` — the three guides say the same things, with labels that exist, and the program opens the right one
- `test_release.py` — what is published, private values, manifest of the update server
- `test_datapack_manifest.py`, `test_dynamic_company_filters.py`, `test_telemetry_state.py`

Rules for a new test:

- Import `support` first. It gives a temporary profile, refuses the network, replaces `QSettings` and starts Qt without a screen: a test must never reach the data of the user.
- `DatabaseTestCase` gives an empty database with one company, client, partner and supplier, and builders such as `make_invoiced_shipment()`.
- Never put a `Mock` on a class derived from a Qt class: PySide takes it for a slot and the process ends. Use a plain function.
- GitHub runs the tests and ruff on Python 3.12 and 3.14 (`.github/workflows/tests.yml`).
- A tag `v<version>` makes GitHub test, build and publish the release (`.github/workflows/release.yml`): `tools/make_release.py` on Windows, notes taken from `CHANGELOG.md`. The installer built there has its own SHA-256.
- Delete a window with `discard(widget)`. A window that waits for an answer stops the run after two minutes and says where.
