# Changelog

## 4.5.1 — 2026-12-22

### New

- **New user guide in English, French and Arabic** (`docs/Oudex_User_Guide_*.pdf`): 17 chapters and 33 pictures taken in the language of the guide, with numbered marks, procedures, calculation rules, troubleshooting, glossary, contents and bookmarks. It replaces the previous French guide. The *User guide* button opens the one of the interface language (English for Spanish).
- `tools/make_user_guides.py` and `tools/guide_pictures.py` make the guides again after a change of the program.

### Fixed

- Arabic: amounts, versions, dates and paths inserted in a sentence are no longer shown in reverse order.
- Arabic: a trailer and a client have the same name in every window.
- Attachments window: the labels of the buttons were cut in French and in Spanish.
- Update centre: the window was too small for its texts.
- The filter buttons of the debt pages stayed in French until the language was changed.
- Invoice window: the list of liquidations mixed French words in the other languages.
- Shipment window: the list of final clients had light rows that were hard to read.

### Privacy

- The pictures of the README showed the private contact of the author. They were taken again with the public manifest.
- A new database no longer offers the brand of a real company among its examples. Existing data are not touched.

## 4.5.0 — 2026-12-22

Complete review of 4.4.2: data layer, business rules, every window, every export, updates, the four languages and the build.
The calculation rules (liquidation, commission, net to invoice, payment tolerance) are unchanged. Where a figure shown by the program differs from 4.4.2, the reason is given below.

### New

- **Every company can export its invoices.** A company without a template of its own uses the new standard template, filled with its name, address, tax numbers, bank details and logo. The template of a company is chosen in its record, and new templates can be added without touching the code: a workbook and a small `.json` file that says where each value goes (see `templates/README.md`).
- A company record can hold a **logo**, printed by the standard template.
- **Formal Arabic typeface** (Sakkal Majalla, or the best formal typeface installed on the computer) and a real right-to-left interface.
- Lists: the user can change the width of the columns, and a cut text is shown in full beside the mouse.
- Merged export: one PDF for everything or one file per line, choice of the order of the document groups, progress and cancel.
- `F5` reloads the current page and `Ctrl+Q` closes the program. Both existed in the code of 4.4.2 but did nothing.

### Data safety

- **Restoring or importing a database** first checks the new file, keeps a safety copy of the current database (`avant_import_*.db` in the backup folder), and puts everything back if a step fails. Attachments that could not be restored are listed instead of being ignored. File names inside a pack cannot point outside the archive folder.
- Backups and packs are written completely or not at all: a full disk no longer leaves a damaged file that looks valid.
- **Records still in use cannot be deleted**: a shipment with a liquidation, an invoice, a customs file or payments; a liquidation with an invoice or payments; an invoice with payments. The message says what is still linked.
- An error during a deletion or a save is shown. In 4.4.2 several of them were hidden and the operation seemed to have worked.
- The number of a deleted shipment can be used again.
- The program no longer rewrites company settings at every start.
- When an attachment is replaced, the old file is only given up after the new one has been stored.

### Windows that changed data when they were opened and saved

Opening a record and saving it without touching anything must change nothing. This was checked on every record of a real database. In 4.4.2:

- the **carrier debt** window replaced both advance dates with today's date, erased advance fees and changed transfer fees;
- the **invoice** window replaced the client or the recipient with those of the shipment, and recomputed totals from prices rounded to three decimals;
- the **customs** window could lose the linked shipment, which changed the liquidation and the total of the invoice;
- the **payment** window lost the invoice of an advance, which turned the invoice back to "Non Payée", dropped allocations outside the current filter, and could not save a payment of an archived client;
- the **shipment**, **expense** and **liquidation** windows replaced an archived company, client or supplier with the first one in the list, and emptied a destination, a commodity or a package type missing from the lists.

All of them now keep what is stored.

### Entry

- Numbers can be typed as `1234.5`, `1 234,50` or `1,234.50` in every field. `22 000` was refused and `1,234` was read as 1.
- An invalid number or date is refused with a message instead of being stored as zero.
- The **sale line** of a liquidation is required, as the guide says.
- A payment or an allocation in another currency than the invoice is refused.
- A liquidation that is already invoiced is no longer offered for a new invoice.
- Trailers without any debt yet are offered in the payment window, so a transfer received before the customs file or the invoice can be allocated.
- Adding a reference (client, supplier, brand…) that was archived brings it back instead of failing.
- The lists, dates and number fields have visible arrows.
- The label of the notes of an invoice says that they are printed as its subject ("Objet").

### Amounts and statuses

- **Deleted invoices are ignored** by the coverage of liquidations: a liquidation is no longer shown as partly paid because of an invoice that no longer exists.
- The due amount of an invoice takes into account an advance that names it, even if its allocations are on trailers.
- The status of an invoice is only recomputed when it has payments; a status set by hand is respected.
- Totals are given **per currency**. 4.4.2 added euros, dirhams and ouguiyas together in the dashboard and in the debt lists.
- Closed carrier debts are shown as "Clôturé".
- Amount columns are sorted by value, not by text.
- A payment without any link is labelled "Virement non affecté" everywhere.

### Invoice, liquidation and Excel exports

- The company templates print the recorded unit; one of them always printed "KG".
- A company never receives the bank details of another one: 4.4.2 used the template of another company when it found none.
- Addresses are not repeated ("9, 4B" instead of "9 4B,"; the country is printed once), long subjects and long lists of trailers wrap inside their cell, and deduction lines are printed.
- Amounts are rounded like Excel does (half up).
- An invoice can be exported without Microsoft Excel; the program then says that the layout is simplified.
- The liquidation PDF was rewritten: "Reçu" was always 0.00.
- **Merged export**: documents are linked by shipment, not by trailer number. 4.4.2 mixed the customs files of two shipments that used the same trailer, and missed liquidations and payment receipts of invoices that cover several trailers. All pages of scanned TIFF files are kept. The page opens and refreshes at once instead of freezing for three seconds.
- A report whose file is still open in Excel is saved under another name instead of failing.
- Payments accounting report: the proposed entry credits account 411 when the payment has an invoice, 4191 otherwise. **Have it confirmed by your accountant.**
- Both debt lists have a currency column.

### Search, lists and windows

- The search found records by partner, reference or note but then hid them; what is found is now shown. The search also works in the reference lists and opens the tab that has results.
- Filters follow new companies, clients and the language at once.
- The attachments button works for a record that has no document yet.
- On a 1366 × 768 screen the settings, the backups and the updates were below the window and could not be reached, and two pages were cut on the right. Everything fits now, in the four languages.
- The program starts, resizes and opens its pages faster: the dashboard was loaded three times at start and every page twice.
- A long name in a list no longer widens the window.
- The status column of a table is always visible and whole, and columns can be widened by hand.
- The buttons of the invoice itself are named "Facture Excel" and "Facture PDF", to tell them from those of the list.
- Suggested file names: "Situation expéditions", "Détail liquidation".

### Languages

- Every text exists in French, English, Spanish and Arabic, with its accents. Statuses, types of payment, record sheets, expenses and update messages were partly left in French.
- **Arabic**: amounts, dates and references were shown in reverse order, no row could be selected in the lists by the program, letters were cut by letter spacing, and the language was not fully applied after a restart.
- Reports and PDF documents stay in French.
- The statuses of a shipment (Chargé, Déchargé, Dédouané) are translated.
- The user guide is up to date: 26 pages, pictures made with invented data, and a list of what is new.

### Updates and device tracking

- The program can update itself from the releases of its GitHub repository (`github_repository` in `manifest.json`). An installer is offered only with its SHA-256, which is checked.
- The update server (`update_manifest_url`) still works, alone or beside GitHub: the newest program is offered, and packs of data only come from the server. With neither, updates are off and the window says so.
- Private addresses are in `manifest.private.json`, which is never published. An update leaves it in place.
- The check of the signature of an installer refused valid ones. It is fixed, and `sha256` is supported.
- A download can be cancelled, is no longer cut after five minutes, and is checked before use. The new version is only recorded once it is really installed.
- Device tracking is off when no webhook is configured. When it is configured it can be turned off in the settings; it no longer delays the start or the end of the program.

### Security

- pypdf 7, Pillow 13 and cryptography 51 replace versions with known vulnerabilities in the reading of PDF files and pictures.
- Only `https` addresses are opened for updates, downloads and device tracking.
- A program received as an attachment (`.exe`, `.bat`, `.lnk`, `.vbs` and others) is not started from Oudex. A logo is read only in a known picture format.
- The marker `RESET_DB_ON_FIRST_RUN` no longer deletes the database: the file is renamed and kept. In Program Files, 4.4.2 would have deleted it at every start.
- The personal contacts of the author are no longer in the code: they come from `contact` in the private manifest.

### Installer and repository

- The previous version is set aside while the new one is copied. It comes back whole if the installation fails or is cancelled, and none of its libraries stays after a success. Templates, private manifest and settings of a company are kept.
- The public installer warns before it replaces an internal version.
- The installer speaks French, English, Spanish and Arabic, and is about 50 MB instead of 60.
- Oudex is free software under the GNU GPL version 3. The licences of the libraries are in `THIRD_PARTY_NOTICES.md`.
- `OUDEX_DATA` names another data folder. New tools: `make_demo_database.py`, `make_screenshots.py`, `make_notices.py`, `make_release.py`. GitHub runs the tests on Python 3.12 and 3.14.
- `Lancer_Oudex_Qt.bat` installs the libraries only when needed. `validate_qt_migration.py` works on a copy of the database.

### Under the hood

- `reportlab` is no longer needed: PDF documents are made by Qt.
- The merged export, the invoice export, the settings page, the main window and the start of the program were rewritten or simplified, and code without use was removed.
- Delayed calls no longer reach a window that has been closed, which could end the program.
- Unexpected errors are written to `errors.log` and shown once, instead of once per repetition. If the Fluent interface cannot be loaded, the reason is written there too.
- The tests cover the business rules, the windows, the exports, the restore, the languages and the main window. They never touch the user's data, the registry or the network.
