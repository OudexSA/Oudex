document_title: Oudex User Guide
running_head: Oudex User Guide
running_foot: Version {version}
contents: Contents
chapter: Chapter
figure: Figure
see: Chapter {number}, “{title}”, page {page}
note: Note
important: Important
caution: Caution
tip: Tip
cover_kind: Product documentation
cover_title: User Guide
cover_subtitle: Shipments, customs, liquidations, invoices, payments and documents of an export company
cover_product: Product
cover_product_value: Oudex for Windows, version {version}
cover_edition: Edition
cover_edition_value: December 2026, English
cover_reader: Intended for
cover_reader_value: Operations, invoicing and accounting staff; the person in charge of the computer
cover_system: System
cover_system_value: Windows 10 version 1809 or later, 64-bit
cover_licence: Licence
cover_licence_value: Free software, GNU General Public License version 3
---
# {#about} About this guide

This guide explains how to operate Oudex from the first installation to the closing of a commercial file. Procedures are numbered; do the steps in the order given. Each procedure ends with the result you should see.

## Where to start

| Your role | Read first |
| New user, any role | {ref:start} |
| Operations and logistics | {ref:shipments} and {ref:customs} |
| Invoicing | {ref:liquidations} and {ref:invoices} |
| Accounting and collection | {ref:payments} and {ref:debts} |
| Person in charge of the computer | {ref:data} and {ref:updates} |
| Anyone with an error message on screen | {ref:trouble} |

## How Oudex follows a file

Every trailer goes through the same chain. The data entered at one step are reused at the next one, so enter each step in order and correct a mistake where it was made, not further down.

@flow References | Shipment | Customs | Liquidation | Invoice | Payment

| Step | What is recorded | What it feeds |
| References | Companies, clients, partners, suppliers, transporters and lists | The choices offered in every form |
| Shipment | Trailer, recipient, goods, weights | Everything that follows |
| Customs | Invoice of the customs broker | Customs cost in the liquidation |
| Liquidation | Sales, discount, fees, commission | Net amount to invoice |
| Invoice | Document sent to the client or partner | Amount due |
| Payment | Bank transfer and its allocation | Remaining balance and debts |

## Conventions

| Notation | Meaning |
| [[btn_new]] | A button, field or page, written as it appears on the screen |
| `errors.log` | A file, a folder, or a value to type |
| Number in an amber circle | A mark on a figure, explained under the figure |

> note: Adds information that helps you understand the behaviour of the program.

> important: States a condition without which the operation fails or gives a wrong result.

> caution: Warns that data may be replaced or deleted.

> tip: Suggests a faster way to work.

The companies, people, numbers and amounts shown in the figures are invented.

# {#start} Getting started

## Requirements

| Item | Requirement |
| Operating system | Windows 10 version 1809 or later, or Windows 11, 64-bit |
| Screen | 1366 × 768 or larger |
| Microsoft Excel | Optional. Needed for a PDF invoice identical to the template of the company |
| Internet connection | Optional. Used only to look for updates |

Oudex works on one computer with a local database. It has no user accounts: anyone who can open the Windows session can read and change the data. Protect the session with a password.

## Install the program

1. Close Oudex if an earlier version is open.
2. Run `Oudex_Setup_{version}.exe`.
3. Choose the language of the installer and follow the instructions.
4. Start Oudex from the Start menu.

**Result:** the main window opens on the dashboard. On a computer that already had Oudex, the existing data are kept and appear at once.

> important: If the installer warns that the computer has an internal version made for a company, answer No and ask for the internal installer. The public one does not contain the invoice templates of your companies.

## The main window

![main_window] Main window, on the shipments page
(1) [[nav_save]] and [[nav_referentials]]. Forms have their own save button; this one has an effect only when a form is active.
(2) Search. Filters the rows of the page that is open.
(3) The work pages, in the order of the process.
(4) Language of the interface, and this guide.
(5) [[nav_admin]]: backups, transfers, folders and updates.
(6) Actions of the page.
(7) Filters. They add up with the search.
(8) List of records. The totals above it follow the filters.

## Choose the language

1. Click the language button at the bottom of the sidebar.
2. Choose French, English, Spanish or Arabic.

**Result:** the interface changes at once and the choice is remembered. In Arabic the window is laid out from right to left.

> note: Reports, PDF documents and some checking messages are always in French. They are the documents exchanged with the bank, the accountant and the clients.

## Choose the colours

1. Open [[nav_admin]].
2. Under [[settings_colours]], click [[palette_night]], [[palette_rind]], [[palette_morning]] or [[palette_classic]].

**Result:** the interface changes at once and keeps these colours at the next start. [[palette_morning]] is the light one, and [[palette_classic]] has the colours of the earlier versions. The reports and the invoices do not change.

## Work with lists

All the pages of records work in the same way.

| To… | Do this |
| Open the full record, read-only | Double-click the row, or select it and click [[btn_file]] |
| See the actions of a row | Right-click it |
| Sort | Click the title of the column |
| Change the width of a column | Drag the edge of its title |
| Read a text that is cut | Leave the mouse on it |
| Select several rows (pages with attachments) | Hold `Ctrl` or `Shift` and click |
| Send the visible rows to Excel | Click [[btn_excel]] |
| Reload the page | Press `F5` |

> tip: Filter first, then export. The Excel file contains exactly the rows on the screen, and opens as soon as it is saved.

## Work with forms

1. Click [[btn_new]], or select a row and click [[btn_edit]].
2. Fill in the fields. Lists offer the values of the references.
3. Click [[btn_save]].

**Result:** the form closes and the record stays selected in the list. If a value is missing or not allowed, a message names it and the form stays open with what you typed.

Numbers may be typed as `1234.5`, `1 234,50` or `1,234.50`. Dates use the form year-month-day, for example `2026-03-15`.

# {#dashboard} Dashboard

The dashboard sums up the activity of all the companies. It is read-only and is updated each time it opens.

![dashboard] Dashboard
(1) Number of shipments of each company.
(2) Financial indicators, one amount per currency.
(3) The last ten shipments.
(4) The last ten invoices, with their status.

## Indicators

| Indicator | Calculation |
| [[metric_liq_total]] | Sum of the liquidation amounts |
| [[metric_liq_net]] | Sum of the net amounts to invoice |
| [[metric_liq_comm]] | Sum of the commissions of the partners |
| [[metric_received_payments]] | Sum of the transfers entered |
| [[metric_remaining_to_collect]] | Net to collect minus recorded transfers |

> note: Amounts in different currencies are never added together. A transfer not yet assigned to an invoice counts here, but does not reduce the debt of a client. The two totals can therefore differ.

# {#references} References

The references are the companies, people and lists that the forms offer. Prepare them before the first shipment.

## Our companies

![companies] References, companies tab
(1) One tab per kind of reference.
(2) Create, change or delete a record.
(3) The companies that ship and invoice.

### Create a company

1. Open [[nav_referentials]], then the tab [[partners_tab_companies]].
2. Click [[btn_new]].
3. Fill in the form and click [[btn_save]].

![company_form] Company record
(1) Identity, printed on the invoices. The name is required.
(2) Bank details, printed at the bottom of the invoices.
(3) Invoice template, and the one the program will really use.
(4) Logo printed by the standard template.

> important: Check the bank details twice. They are printed on every invoice, and clients pay to this account.

### How the invoice template is chosen

1. The template selected in the company record, if it belongs to this company.
2. Otherwise, the letterhead template recognised by the name or tax number of the company.
3. Otherwise, the standard template, filled in with the record and its logo.

The line under the field tells which one applies. To add a template of your own, open [[nav_admin]] and click [[settings_folder_templates]]: the folder contains the instructions. Your templates are kept when the program is updated.

## Partners and clients

A **client** buys the goods. A **commercial partner** receives them on consignment, sells them to final clients and keeps a commission. Both are in the same list.

![client_form] Record of a client or partner
(1) Name, required and unique.
(2) Tick it when the record is a partner. This decides where the name is offered: consignment sales need a partner, direct sales need a client.

## Suppliers and transporters

- **Suppliers** include customs brokers. A broker must exist here before its invoice can be entered.
- **Transporters** need only a name, a company and a telephone number.

## Lists

The tab [[partners_tab_lists]] holds the short lists: cities, currencies, payment methods, units, statuses, brands, goods types and others.

![lists] Configuration lists, shipment statuses

## Delete a reference

A deleted reference disappears from the choices but stays on the records that use it. To bring it back, create it again with the same name: the former record is reactivated.

# {#shipments} Shipments

A shipment is one trailer sent on one date by one company. All the later documents are attached to it.

![shipments] Shipments page
(1) Create a shipment.
(2) Record the weight found on arrival.
(3) Financial report, and state of the documents of each file.
(4) Show files with or without given documents.
(5) Kinds of documents already attached to the selected row.

## Create a shipment

**Before you start:** the company and the recipient exist in the references.

1. On the page [[nav_shipments]], click [[btn_new]].
2. Enter the export number, the date and the company.
3. Choose the type of recipient, the recipient and the sale mode.
4. Enter the truck, the trailer, the seal and the driver.
5. Enter the goods, the packages and the gross weight.
6. Click [[btn_save]].

![shipment_form] Shipment form, general information and transport
(1) Export number, required and unique among active shipments.
(2) Direct client or commercial partner.
(3) The recipient, required. The list follows the choice above.
(4) **Directe** for a sale to a client, **Consignation** for goods entrusted to a partner.
(5) Allows the trailer to be shared between several final clients.
(6) Trailer number. It links the customs, liquidation and invoice.

![shipment_form_goods] Shipment form, goods
(1) Goods, brand and packaging, from the lists.
(2) Packages and gross weight at loading.
(3) Net weight. The reception fills it in.
(4) Progress of the shipment.

> important: Two shipments cannot have the same company, date, trailer and seal. A trailer may be used again at another date.

### Share a trailer between several final clients

1. Choose a partner as recipient, and the sale mode **Consignation**.
2. Tick [[lbl_multi_final_clients_toggle]].
3. Tick at least two clients in [[lbl_final_clients]].
4. Enter the net weight or the number of packages, then save.

**Result:** one liquidation can be entered for each final client, within the packages and the weight of the trailer. This option cannot be removed once a liquidation exists.

## Record the reception

1. Select the shipment and click [[btn_reception]].
2. Enter the weight found by the recipient and click [[btn_validate]].

![reception] Reception weight

**Result:** the net weight and time of reception are recorded, and the status becomes [[status_value_received_partner]]. The liquidation and invoice amounts that depend on the weight are recalculated.

## Statuses

| Status | Use |
| [[status_value_loaded]] | The trailer is loaded and has not left |
| [[status_value_en_route]] | The trailer is on the road |
| [[status_value_received_partner]] | The weight on arrival has been recorded |
| [[status_value_unloaded]] | The goods are out of the trailer |

## Find incomplete files

1. In [[ship_docs_filter_title]], choose [[ship_docs_without]].
2. Click [[btn_pieces]] and tick the documents to look for.

**Result:** the list shows the shipments that have none of the ticked documents. With [[ship_docs_with]], it shows those that have all of them.

[[btn_shipments_status_export]] exports the same control to Excel. A file is complete when it has a liquidation, a customs invoice, a client invoice and a payment.

# {#customs} Customs

This page records the invoices of the customs brokers. Their amount is deducted in the liquidation of the shipment.

![customs] Customs page
(1) Create, change or delete a record.
(2) Filters by company and client.
(3) Kinds of attachments of the selected row.
(4) Number of visible rows. The total is at the other end of the line.
(5) List of the customs invoices.

## Record a customs invoice

**Before you start:** the shipment exists, and the broker is among the suppliers.

1. Click [[btn_new]].
2. Fill in the form and click [[btn_save]].
3. Attach the invoice of the broker (see {ref:attachments}).

![customs_form] Customs form
(1) Company and client of the shipment.
(2) Trailer. With the company and the date, it finds the shipment.
(3) The broker, chosen among the suppliers.
(4) Number and date of the invoice of the broker.
(5) Amount, greater than zero.

**Result:** the record is linked to the shipment of the same company and trailer that comes just before the invoice date. The amount appears in the liquidation of this shipment.

> important: A trailer is used many times. If the date is wrong, the cost can go to another trip. Check the shipment in the full record after saving.

# {#liquidations} Liquidations

The liquidation turns the sales of a trailer into the net amount to invoice. For a consignment, it is the account given by the partner.

![liquidations] Liquidations page
(1) PDF of the selected liquidation.
(2) Excel summary of the visible liquidations.
(3) Excel detail of the calculation.
(4) Filters, including paid and unpaid liquidations.

## Record a liquidation

**Before you start:** the shipment exists, its net weight is known and the customs invoice is entered.

1. Click [[btn_new]].
2. Choose the company, the partner or client, and the trailer.
3. Click [[btn_add_line]] and enter each sale.
4. Check the discount, the fees and the commission.
5. Compare the net amount with the document of the partner.
6. Click [[btn_save]].

![liquidation_form] Liquidation form
(1) Trailer. It brings the weight and the customs cost.
(2) Discount rate, 10 % on a new liquidation.
(3) Fees deducted before the commission.
(4) Difference accepted to match the partner's document.
(5) Liquidation amount, base of the commission.
(6) Customs cost, imported from the customs page.
(7) Net to invoice. Changing it adjusts the reconciliation.
(8) Sales lines. At least one sale is required.

![sale_line] Sales line

The amount of a line is the net weight, or the number of packages when there is no weight, multiplied by the unit price. The type [[liq_line_deduction]] records an amount to subtract before the commission.

## How the amounts are calculated

= [[lbl_discount_amount]] = [[lbl_gross_sales]] × [[lbl_discount_rate]]
= [[lbl_base_sale]] = [[lbl_gross_sales]] − [[lbl_discount_amount]] − [[lbl_manual_fees]] + [[lbl_tva_info]]
= [[lbl_commission_amount]] = [[lbl_base_sale]] × [[lbl_commission_rate]]
= [[lbl_net_amount]] = [[lbl_base_sale]] − [[lbl_commission_amount]] − [[lbl_customs]] + [[lbl_other_manual_fees]]

**Example.** Gross sales of 20 000.00, a discount of 10 %, no fees or VAT, a commission of 3 % and customs of 4 000.00:

| Line | Calculation | Amount |
| [[lbl_discount_amount]] | 20 000.00 × 10 % | 2 000.00 |
| [[lbl_base_sale]] | 20 000.00 − 2 000.00 | 18 000.00 |
| [[lbl_commission_amount]] | 18 000.00 × 3 % | 540.00 |
| [[lbl_net_amount]] | 18 000.00 − 540.00 − 4 000.00 | 13 460.00 |

> caution: A new liquidation starts with a discount of 10 % and a commission of 3 %. Replace them with the rates agreed with the partner.

## Rules

- A shipment has one liquidation, except when it is shared between several final clients.
- A direct sale needs a client; a consignment needs a partner.
- A liquidation that is invoiced or paid cannot be deleted. Delete the payment, then the invoice, first.

# {#invoices} Invoices

![invoices] Invoices page
(1) Invoice in Excel, with the template of the company.
(2) Invoice in PDF, ready to send.
(3) Filters, including the status of payment.

## Invoice a liquidation

**Before you start:** the liquidation is saved and checked.

1. Click [[btn_new]].
2. Choose the shipment or the trailer. The company, client, currency and liquidation are filled in.
3. Click [[btn_prefill_shipment]] to create the lines.
4. Check the invoice number, the lines and the total.
5. Click [[btn_save]].

![invoice_form] Invoice form
(1) Invoice number, required and unique in each company.
(2) Addressed to the client or to the partner.
(3) Shipment invoiced.
(4) Liquidation that gives the amount.
(5) Special cases, explained below.
(6) VAT and discount applied to the whole invoice.
(7) Subject, printed on the invoice.
(8) Create the lines, or take the liquidation again.
(9) Total including VAT.

**Result:** the invoice appears in the list with the status [[status_value_unpaid]].

= [[lbl_total_ttc]] = lines × (1 − [[lbl_discount_pct]]) × (1 + [[lbl_tva_pct]])

### Options

| Option | Effect |
| [[lbl_multi_ship_invoice]] | One invoice for several trailers, or an advance |
| [[lbl_group_trailer_liquidations]] | One invoice for several liquidations of a trailer; only when it is addressed to a partner |
| [[lbl_keep_link]] | Keeps the reference to the shipment for information |
| [[lbl_ht_invoice]] | No VAT is added, whatever the rate |

### After a change in the liquidation

The linked invoice follows by itself: its first line is recalculated and the lines you added are kept. [[btn_update_from_liq]] and [[btn_recalc_liq]] do the same from the form.

## Create an advance invoice

1. Click [[btn_new]] and choose the company and the recipient.
2. Tick [[lbl_multi_ship_invoice]].
3. Tick the trailers concerned.
4. Click [[btn_add_line]] and enter the lump sum.
5. Enter the invoice number and save.

![advance_invoice] Invoice for several trailers
(1) Option that shows the list of trailers.
(2) Trailers covered by the invoice.
(3) Add the line of the advance.

![invoice_line] Line of an advance; the quantity `ff` means a lump sum

## Export and send

1. Select the invoice.
2. Click [[btn_invoice_pdf]] or [[btn_invoice_excel]].
3. Choose the folder. The program remembers it.

!![printed_invoice] Invoice made with the standard template || [printed_liquidation] PDF of the liquidation

> note: Without Microsoft Excel, the PDF has a simplified layout and the program says so. The figures are the same.

## Statuses

The status follows the payments: [[status_value_unpaid]], [[status_value_partial]] or [[status_value_paid]]. An invoice with a payment cannot be deleted and its currency cannot change.

# {#payments} Payments

A payment is a bank transfer received. Its allocation says which invoices it settles.

![payments] Payments page
(1) Correct an advance recorded on a grouped invoice.
(2) Report for the accountant.
(3) Filters by company, payer and client.

## Choose the type of payment

| Type | When to use it |
| [[payment_kind_single]] | The transfer settles one invoice, in full or in part |
| [[payment_kind_multi]] | The transfer is shared between several invoices or trailers |
| [[payment_kind_unassigned]] | The transfer is received, and its invoice does not exist or is not known |

## Record the payment of one invoice

1. Click [[btn_new]] and choose [[payment_kind_single]].
2. Choose the company, the payer and the invoice.
3. Enter the date, the amount sent and the transfer fee.
4. Check the amount received by the bank, then save.
5. Attach the transfer receipt.

![payment_single] Payment of one invoice
(1) Type of payment.
(2) The payer is a client or a partner.
(3) Invoice, with its amount due.
(4) Amount sent by the payer. It settles the invoice.
(5) Fee kept by the banks.
(6) Amount credited to your account.

**Result:** the amount due and the status of the invoice are updated.

> important: The invoice is settled by the amount sent, not by the amount received. The fee is recorded apart, so the client is not asked for it again.

## Share a transfer between several invoices

1. Click [[btn_new]] and choose [[payment_kind_multi]].
2. Choose the company and the payer, then enter the amount.
3. Tick the invoices settled by the transfer.
4. Click [[btn_prefill]], or type the share of each invoice.
5. Check that the allocated total equals the payment, then save.

![payment_multiple] Transfer shared between several invoices
(1) Type of payment.
(2) Shares the amount in proportion to the amounts due.
(3) Invoices of the payer, with the amount due and allocated.
(4) Trailers without an invoice, for an advance.
(5) Total allocated, compared with the payment.

| Check | Rule |
| Share of an invoice | Not more than its amount due |
| Total of the shares | Not more than the payment; a difference of up to 3 is accepted |
| Currency | The same for the payment and the invoices |

## Assign a transfer received earlier

1. Select the unassigned transfer and click [[btn_edit]].
2. Change the type to [[payment_kind_single]] or [[payment_kind_multi]].
3. Choose the invoice or invoices, then save.

## Repair a grouped advance

Use [[btn_repair_advance]] when payments were recorded on a grouped invoice and the detailed invoices of the same trailers were made later. The program shows the payments and the invoices concerned, asks for confirmation, then shares the payments in proportion.

> caution: Create a backup before this operation (see {ref:data}).

## Accounting report

1. Click [[btn_accounting_report]].
2. Choose the company, the client and the period.
3. Click [[btn_export]].

![accounting_report] Settings of the accounting report

The Excel report gives the amount sent, the fee, the amount received and the trailer. It proposes account 411 for a payment with an invoice and 4191 for an advance. Have these accounts confirmed by your accountant.

# {#debts} Debts

## Client debts

This page compares what each client or partner owes with what has been paid. It is calculated from the liquidations, invoices and payments, and cannot be edited.

![client_debts] Client debts
(1) Filters by company and client.
(2) One row per liquidation, with the invoiced, paid and remaining amounts.

| Status | Meaning |
| [[status_value_not_invoiced]] | The liquidation has no invoice yet |
| [[status_value_open]] | An amount remains to be paid |
| [[status_value_settled]] | Paid. A remainder of up to 3 is accepted |

### Find the real balance

A client may have sent money that is not assigned to any trailer yet. Two documents take it into account:

- [[btn_client_balances]] creates an Excel workbook: for each client, what remains by age, the amounts received to deduct and the real balance. The second sheet lists the trailers to follow, from the oldest to the most recent.
- [[btn_client_statement]] creates a PDF to send to the client of the selected row.

= Real balance = remaining on the trailers − amounts received and not assigned

> tip: Assign the waiting transfers first: the statement is then clearer for the client.

## Partner view

The page [[nav_partner_view]] shows the season from the side of the partner, for all the companies together. Each tab answers one question:

- [[pv_tab_received]]: the trailers that the partner received, by company.
- [[pv_tab_sold]]: what they sold, by client, with their commission and the average price per kilo.
- [[pv_tab_to_pay]]: what they still have to transfer, advances included.
- [[pv_tab_to_collect]]: what their clients have not paid yet.
- [[pv_tab_customs]]: the customs of each trailer, and who paid them.
- [[pv_tab_movements]]: all the money received, paid out or given back.

![partner_view] Partner view
(1) The question: received, sold, to pay, to collect.
(2) The totals, or the detail by trailer.
(3) Record what a client paid.

Double-click a company or a client to see its trailers. [[btn_partner_statement]] prints the statement of the tab, and [[btn_partner_report]] puts all the tabs in one Excel workbook. Both follow the filters in use.

### Record the money of the partner

1. Select a trailer, or none for an advance.
2. Click [[pv_kind_receipt]], [[pv_kind_company]], [[pv_kind_refund]] or [[pv_kind_customs]].
3. Enter the amount that was really transferred, even when it is not the expected one.
4. Save.

An advance from a client pays their oldest sales. An amount that is too high stays visible on its trailer, in the column [[pv_client_back]]. If you accept a small difference, tick [[pv_settle]].

= Left to collect = sales + amounts given back − amounts received − customs paid by the client

> note: [[pv_kind_company]] creates a payment in the page [[nav_payments]]. Do not enter it a second time.

## Carrier debts

Each shipment has a row for the cost of its transport.

![carrier_debts] Carrier debts
(1) Open the transport account of the selected shipment.
(2) Transport cost, advances and remaining balance.

### Record the cost and the advances

1. Select the shipment and click [[btn_edit]].
2. Enter the transport cost and the currency.
3. Enter the first two advances, with their fees and dates.
4. Click [[btn_add_line]] for each further payment.
5. Save.

![carrier_debt_form] Transport account
(1) Agreed cost of the transport.
(2) Advance paid to the carrier. The fees are entered apart.
(3) Closes the debt by hand.
(4) Payments after the second advance.

= Remaining = transport cost − advances − additional payments

> note: Transfer fees do not reduce the debt to the carrier. The debt closes by itself when the transport cost is fully paid.

# {#attachments} Attachments

Shipments, customs records, liquidations, invoices and payments can hold files. Oudex copies each file into its archive, so the original can be moved or deleted.

![attachments] Attachments of a shipment
(1) Filter by file name.
(2) Kind of the document to add.
(3) Add one or more files of this kind.
(4) Copy files to a folder.
(5) Files of the record, with their kind and date.

## Kinds of documents

| Record | Kinds |
| Shipment | CMR, packing list, phytosanitary certificate, CMR France, invoice, driver sheet, weight sheet, discharge CMR |
| Customs | Customs invoice, other |
| Liquidation | Liquidation, other |
| Invoice | Invoice PDF, other |
| Payment | Transfer receipt, other |

## Add a document

1. Select the row and click [[btn_pieces]].
2. Choose the kind of document.
3. Click [[btn_add]] and choose the file.

**Result:** the file is in the list, and its kind appears above the table when the row is selected.

> tip: Choose the exact kind. The document filter and the merged export depend on it.

## Export documents

1. Select the rows, if you do not want all of them.
2. Click [[btn_export_pj]].
3. Choose the source, the kind, the company, the client and the dates.
4. Click [[btn_export]] and choose a folder.

![attachment_export] Export of attachments

The copies are named after the kind and the trailer. An existing file is never replaced.

> note: For your safety, Oudex does not start a program received as an attachment.

# {#merge} Merged file export

This page puts the documents of one or more trailers in a single PDF, in the order you choose.

![merged_export] Merged file export
(1) Search, company and client.
(2) Groups of documents to include, with their order.
(3) Shipment documents to include.
(4) Tick or clear all the visible rows.
(5) Start the export.
(6) Trailers, with the documents available for each one.

## Make a file

1. Tick the trailers.
2. Tick the groups of documents and set their order: 1 comes first.
3. Click [[att_merge_export_single]] for one PDF, or [[att_merge_export_folder_line]] for one PDF per row.
4. Choose where to save.

**Result:** a message gives the number of documents merged and lists those that could not be.

| Situation | What the program does |
| The invoice or liquidation has an archived PDF | Uses it |
| It has none | Creates it |
| PDF or picture | Adds it |
| Word, Excel or another format | Leaves it out and reports it |
| PDF protected by a password | Leaves it out and reports it |

# {#reports} Reports

All the reports open in Excel, except the liquidation and the client statement, in PDF. They use the visible rows and are in French; the lists follow the language of the interface. The filters used and the key amounts are at the top of each sheet. Filter the table in Excel: the totals follow. Each sheet prints on A4 paper.

| Report | Where | Content |
| [[btn_excel]] | Every list | The rows and columns on the screen |
| [[btn_shipments_situation_export]] | [[nav_shipments]] | Amounts, payments and next step of each shipment |
| [[btn_shipments_status_export]] | [[nav_shipments]] | Documents present and missing |
| [[btn_liquidations_situation_export]] | [[nav_liquidations]] | Summary of the liquidations and their payment |
| [[btn_liquidation_detail_excel]] | [[nav_liquidations]] | Detail of the calculation, average prices and analysis |
| [[btn_pdf]] | [[nav_liquidations]] | Printable liquidation |
| [[btn_accounting_report]] | [[nav_payments]] | Transfers, fees and accounts |
| [[btn_client_balances]] | [[nav_client_debts]] | Real balance and age of the debts |
| [[btn_client_statement]] | [[nav_client_debts]] | Statement of account in PDF |
| [[btn_partner_report]] | [[nav_partner_view]] | Sales, commission and balance of the partner |

# {#data} Data and backups

The data belong to you and stay on this computer. Nobody else makes copies of them: backups are your responsibility.

![settings] Settings page
(1) Backups, transfers, reset and updates.
(2) Open the folders of the program.
(3) Colours of the interface.
(4) Where the documents, exports and backups are.
(5) Version of the program and of the data.

## Back up

1. Open [[nav_admin]] and click [[btn_create_backup_zip]].
2. Choose a folder.
3. Copy the file to an external disk or to a protected online storage.

**Result:** one ZIP file holds the database and all the attachments.

> important: Back up at least once a week, and before every update, import or repair. A backup kept only on the same computer is lost with it.

## Restore

1. Click [[btn_restore_backup]] and choose the file.
2. Read the confirmation and accept.

**Result:** the data of the backup replace the current ones. The program first keeps a copy of the current database and shows where it is.

> caution: Everything entered since the backup disappears from the program.

## Move data to another computer

Install the same version of Oudex on both computers.

| Need | On the first computer | On the second computer |
| Everything | [[btn_export_data]] | [[btn_import_data]] |
| Database, without the files | [[btn_export_data_db_only]] | [[btn_import_data_db_only]] |
| Database and recent files | [[btn_export_data_recent]] | [[btn_import_data_recent]] |

> caution: An import replaces the database of the second computer. It does not combine the two. Let one person at a time enter data, then pass the file on.

## Factory reset

[[btn_factory_reset]] deletes the database and the archived attachments, and starts from an empty database. Backups and exports are kept. The answer proposed is No.

## Folders

| Content | Place |
| Database and settings | `%APPDATA%\Oudex` |
| Attachments | `%APPDATA%\Oudex\storage\Archives` |
| Exports | `%APPDATA%\Oudex\storage\Exports` |
| Backups | `%APPDATA%\Oudex\storage\Backups` |
| Your invoice templates | `%APPDATA%\Oudex\templates` |
| Error report | `errors.log`, in the folder of the database |

Computers that used the program under its former name keep the folder `%APPDATA%\TradeManagerPro`.

# {#updates} Updates and security

## Update the program

Oudex looks for a new version when it starts, if there is a connection. You can also look at any time.

1. Create a backup.
2. In [[nav_admin]], click [[btn_verify_updates]].
3. If a new version is available, click [[btn_update_prog]].
4. Accept. The program downloads the installer, checks it, closes and starts the installation.

![updates] Update centre
(1) Look for updates.
(2) Version on this computer.
(3) Version available. It is highlighted when it is newer.
(4) Install this item.
(5) Progress and result.

**Result:** the new version opens with the same data.

The three other rows are for companies that distribute their data from a private server. Without such a server they stay inactive.

> caution: [[btn_update_data]] and the two rows below it replace the data of this computer with those of the server. A backup is made first.

## What protects your data

- An installer is accepted only if its SHA-256 checksum is the published one.
- Updates are read only from secure `https` addresses.
- No data about your activity are sent when looking for an update. The site that hosts the updates sees the address of your connection, as with any page.
- Your own templates and settings are kept by updates.

## What you must protect

- Lock the Windows session when you leave the computer.
- Do not send a backup by ordinary e-mail: it contains bank details and all your clients.
- Download Oudex only from its official page: `github.com/OudexSA/Oudex`.

# {#trouble} Troubleshooting

Read the message completely, then look for the situation below. A refused operation changes nothing in the data.

## Entry

| Situation | Cause | What to do |
| A name is missing from a list | The reference does not exist or was deleted | Create it in the references |
| A partner is not offered | It is not marked as a partner | Tick [[lbl_is_partner]] in its record |
| The shipment number is refused | An active shipment has it | Search for it, then use the next number |
| The customs cost is zero in the liquidation | No customs record is linked to this shipment | Check the company, trailer and date of the customs record |
| A liquidation cannot be deleted | It is invoiced or paid | Delete the payment, then the invoice |
| The currency of an invoice cannot change | It has a payment | Correct the payment first |
| An allocation is refused | It is more than the amount due, or the currency differs | Correct the share or the payment |
| A client still owes after a transfer | The transfer is not assigned | Edit it and choose the invoice |

## Documents

| Situation | Cause | What to do |
| The PDF invoice has a simple layout | Microsoft Excel is not available | Install Excel, or send the PDF as it is |
| The wrong template is used | The template belongs to another company or is missing | Read the line under [[lbl_invoice_template]] in the company record |
| A file cannot be saved | It is open in another program | Close it and export again |
| A document is missing from the merged PDF | Its format is not supported, or it has a password | Convert it to PDF without a password and attach it again |

## Program

| Situation | Cause | What to do |
| The installer says that Oudex is open | The program is still running | Close it, then click Retry |
| The check for updates fails | No connection, or it is blocked | Check the connection and try again |
| The data seem to be missing | A filter or a search is active | Clear the search and set the filters to All |
| An unexpected error appears | See `errors.log` | Note what you were doing and send this file to your support |

> important: Before you send `errors.log`, open it and check that it holds nothing confidential.

# {#appendix} Appendix

## Keyboard shortcuts

| Keys | Action |
| `F5` | Reload the page |
| `Ctrl+Q` | Close the program |
| `↑` `↓` then `Enter` | Move in the sidebar and open a page |
| `Tab` | Next field |
| `Esc` | Close a form without saving |

## Glossary

| Term | Meaning |
| Advance | Amount received before the final invoice |
| Allocation | Share of a payment given to an invoice or a trailer |
| Amount due | Part of an invoice not yet paid |
| CMR | International consignment note for road transport |
| Consignment | Sale by a partner on behalf of the exporter, against a commission |
| Final client | Buyer of goods sold by a partner |
| Liquidation | Account of the sales of a trailer, down to the net amount to invoice |
| NIF, NIS, RC | Tax, statistical and trade register numbers |
| Phytosanitary certificate | Official document on the health of plants |
| Reconciliation | Amount that explains a difference with the partner's document |
| RIB, SWIFT | Bank account number and international bank code |

## Daily and monthly checks

| When | Check |
| Every day | Shipments on the road; receptions to record; transfers to assign |
| Every week | Files without documents; liquidations not invoiced; backup copied elsewhere |
| Every month | Client and carrier debts; accounting report; restoring a backup on another computer |
