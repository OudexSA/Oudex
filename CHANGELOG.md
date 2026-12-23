# Changelog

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
