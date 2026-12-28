# Changelog

## 4.8.2 — 2026-12-28

- *Panda night* is now the default set of colours. A set already chosen in *Settings* is kept.

## 4.8.1 — 2026-12-27

- New icon: the watermelon panda replaces the penguin in the program, its shortcuts, the installer, the user guides and the repository.
- The panda stands beside the name of the program, at the top of the menu.
- The colours follow the panda, deep green and cream: the sets *Watermelon rind* (default), *Panda night* and *Morning*, the Excel reports, the PDF documents and the general invoice template. *Classic* and the invoice templates of the companies do not change.

## 4.8.0 — 2026-12-27

- New identity: the watermelon penguin is the icon of the program, of its shortcuts and of the installer, and the interface takes its colours.
- *Settings* has a choice of four sets of colours: *Watermelon rind* (default), *Penguin night*, *Morning* (light) and *Classic*, the colours of the earlier versions. The change is immediate and kept for each Windows user.
- Excel reports, PDF documents and the general invoice template use the new colours, the same for everybody. The invoice templates of the companies do not change.
- User guides: new look and pictures, and a section on the colours, in the three languages.
- `tools/make_brand.py` makes every picture of the brand from `brand/logo.png`.

## 4.7.0 — 2026-12-24

- New page *Partner view*: the season from the side of the partner, for all the companies together. Its tabs show the trailers received from the companies, those sold to the clients, what is still to pay to the companies, what the clients still have to pay, the customs, and all the movements of money. Each tab has the totals by company or client, and the detail by trailer.
- The partner can record what really happened with the money: a receipt from a client for a trailer, an advance, an amount given back, customs that the client paid, and a transfer or an advance to a company. An amount that is not the expected one is accepted, and the difference stays visible on its trailer. A trailer can be closed in spite of a small difference.
- *Statement (PDF)* for each tab, and *Full report* (Excel) with all the tabs, with the filters in use.
- New table `partner_operations`. It is created at the first start; the existing data does not change.
- User guides: a section on the partner view, in the three languages.

## 4.6.1 — 2026-12-24

- Corrected: after the data of a season were removed to start a new one, the update center offered the packs of the old season again, and one click brought them back. A database that already received a pack is now offered newer packs only. A new installation and a factory reset are still offered every pack.
- README: how to keep a finished season and open it beside the current one.

### Device tracking workbook

For those who installed the Google Apps Script of `docs/`; the program itself sends the same events.

- *Appareils* tells, for each installation, whether it is used, whether it is up to date, its openings and its time of use over 30 days. A column is left for remarks. An installation replaced by a newer one on the same computer is set apart.
- Corrected: a closing reported at the next start was written above later events, and *Appareils* showed it as the last action.
- Heartbeats update *Appareils* and no longer fill the history. Dates and durations are real values, each action has one name, and one column gives the last data pack instead of three.
- An application of the owner can read the tracking with a key of its own.
- The first event received converts an existing workbook; its old sheets are kept, hidden.

## 4.6.0 — 2026-12-24

New reports say what each client really owes, and every Excel report and PDF document has a new layout, in the colours of the interface.

### Accounts of the clients

- *Aged balance* (page Client debts, Excel): for each client, what remains on the trailers by age, the money received that is not assigned yet, and the real balance. A second sheet lists the open trailers, the oldest first, with what to do for each.
- *Client statement* (page Client debts, PDF): a statement ready to send, with the trailers to pay, the transfers received, the balance and the bank details of the company.
- Corrected: the page Client debts counted a debt twice when a trailer had its own invoice and was also linked to another one, such as an advance. It now shows the same amounts as the page Liquidations.

### More useful reports

- *Shipments situation*: brand, net weight, amounts received and due, and the next step of each file (to clear, to liquidate, to invoice, to collect, done) with its age.
- *Liquidation detail*: weight sold, average price and net amount per kilo, and a sheet *Analyse* by client, month, company and final client.
- *Accounting report*: a sheet by month and company with the rate of the bank fees, and the share of each invoice in a transfer.
- *File status*: days since the loading for incomplete files. *Liquidations situation*: age of what remains.
- *Liquidation PDF*: number of packages and totals of the sale lines.

### Excel

- A dark title band gives the title, the filters used, the export date and the key figures, as the cards of the dashboard. Statuses are green, yellow or red, and amounts still due are red.
- Dates and amounts are real dates and numbers. The totals and the key figures follow the filter of the table, and their results are also readable on a phone, in a preview and in the protected view.
- Every sheet prints on A4 pages at full width, with its headings on each page and a page number. Texts are no longer cut, and long lists of invoices or trailers are wrapped between two references.
- List exports follow the language of the interface, right to left in Arabic.
- Amounts in different currencies are never added together: there is one total per currency in all the reports.
- *Liquidations situation*: the 21 columns are now two readable sheets, the amounts and the follow-up of the payments, then one page per company and the payments still to assign.
- *Liquidation detail*: no merged cells any more, so the lines can be sorted and filtered. The product and the final client of each line are included.
- *Accounting report*: the proposed entries are one continuous table with the document, the account, the invoice and the trailer, ready to be filtered or copied.

### PDF

- Partner liquidation: company logo and details, key figures, and one calculation from the gross sales to the remaining amount.
- Invoices of companies without a template of their own, with or without Excel: same new style. The templates of the companies are unchanged.

## 4.5.1 — 2026-12-22

Oudex follows every shipment from the loading to the last payment: reference data, shipments, customs clearance, partner liquidations, invoices, payments, debts, and the documents that go with them. The interface is in French, English, Spanish and Arabic (right to left), and the data stay on the computer, in a SQLite file.

### User guide

- Illustrated user guide in English, French and Arabic (`docs/Oudex_User_Guide_*.pdf`): 17 chapters and 33 pictures taken in the language of the guide, with numbered marks, procedures, calculation rules, troubleshooting, glossary, contents and bookmarks. The *User guide* button opens the one of the interface language (English for Spanish).
- `tools/make_user_guides.py` and `tools/guide_pictures.py` regenerate the guides.

### Shipments, customs and liquidations

- Shipments for a direct client or for a partner on consignment, with several final clients if needed, and a view of the documents that are still missing.
- Partner liquidations: gross sales, discount, fees, recoverable VAT, commission, customs costs and net amount to invoice.
- The sale line of a liquidation is required, and a liquidation that is already invoiced is not offered for a new invoice.
- A trailer and a client carry the same name in every window.

### Invoices, payments and debts

- Invoices for one or several trailers, and advance invoices, exported to Excel and PDF with the template of each company. A company without a template of its own uses the standard template, filled with its name, address, tax numbers, bank details and logo.
- Payments for one invoice, split between several invoices or trailers, or received before the invoice exists. Statuses and amounts due follow, and a payment in another currency than the invoice is refused.
- Client and carrier debts, with totals per currency.

### Documents and exports

- Attachments on every record, and one merged PDF with all the documents of a file.
- Excel reports, backups and restore. Restoring or importing a database first checks the new file, keeps a safety copy of the current database, and puts everything back if a step fails.
- Records still in use cannot be deleted: the message says what is still linked.

### Languages

- Every text exists in French, English, Spanish and Arabic, with a formal Arabic typeface and a real right-to-left interface.
- Arabic amounts, versions, dates and paths inserted in a sentence are shown in the right order.
- Reports and PDF documents stay in French.

### Updates and safety

- The program can update itself from the releases of its GitHub repository. An installer is offered only with its SHA-256, which is checked.
- Only `https` addresses are opened for updates and downloads. A program received as an attachment is not started from Oudex.
- Unexpected errors are written to `errors.log` and shown once.

### Installer

- Windows 10 (1809) or later, 64-bit. The installer speaks French, English, Spanish and Arabic.
- Oudex is free software under the GNU GPL version 3. The licences of the libraries are in `THIRD_PARTY_NOTICES.md`.
- GitHub runs the tests on Python 3.12 and 3.14.
