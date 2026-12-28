<div align="center">

<img src="docs/banner.png" alt="Oudex — Export and trading management" width="100%">

[![Release](https://img.shields.io/github/v/release/OudexSA/Oudex?color=1f7a41&label=release)](https://github.com/OudexSA/Oudex/releases/latest)
[![Tests](https://github.com/OudexSA/Oudex/actions/workflows/tests.yml/badge.svg)](https://github.com/OudexSA/Oudex/actions/workflows/tests.yml)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE.txt)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2B-1f7fd1.svg)](https://github.com/OudexSA/Oudex/releases/latest)
[![Python](https://img.shields.io/badge/python-3.12%20%7C%203.14-22b573.svg)](requirements_qt.txt)

**[⬇ Download Oudex for Windows](https://github.com/OudexSA/Oudex/releases/latest)** ·
[User guide EN](docs/Oudex_User_Guide_EN.pdf) ·
[Guide FR](docs/Oudex_User_Guide_FR.pdf) ·
[الدليل بالعربية](docs/Oudex_User_Guide_AR.pdf) ·
[Changelog](CHANGELOG.md)

</div>

---

**Oudex replaces the pile of spreadsheets of an export company.** It follows every trailer from the loading to the last payment, and answers the questions that matter: which file is blocked, what each client really owes, and what is left once customs and commission are paid.

- **Free and open source**, without account, subscription or cloud: the data stay on your computer, in one SQLite file.
- **Four languages**: French, English, Spanish and Arabic, with a real right-to-left interface.
- **Comfortable for the eyes**: four sets of colours, dark or light, chosen in the settings.
- **Made for consignment sales**: partner liquidations, commission, customs costs, advances, split payments.
- **Documents ready to send**: invoices with your own template, client statements, reports for the accountant.

Try it in two minutes with [invented data](#try-it-with-invented-data). If Oudex is useful to you, a ⭐ helps other companies find it.

## Screenshots

All the data in the pictures are invented.

| Dashboard | Shipments |
| --- | --- |
| ![Dashboard](docs/screenshots/dashboard-overview.png) | ![Shipments](docs/screenshots/shipments-workspace.png) |
| **Settings, backups and updates** | **Arabic interface** |
| ![Settings](docs/screenshots/update-backup-center.png) | ![Arabic interface](docs/screenshots/arabic-interface.png) |
| **Aged balance of the clients (Excel)** | **Client statement (PDF)** |
| ![Aged balance](docs/screenshots/aged-balance.png) | ![Client statement](docs/screenshots/client-statement.png) |

## What it does

The work follows one chain: **references → shipments → customs → liquidations → invoices → payments → debts and exports**.

- **Shipments** for a direct client or for a partner on consignment, with several final clients if needed, and a view of the documents that are still missing.
- **Partner liquidations**: gross sales, discount, fees, recoverable VAT, commission, customs costs and net amount to invoice.
- **Invoices** for one or several trailers, and advance invoices, exported to Excel and PDF with the template of each company.
- **Payments** for one invoice, split between several invoices or trailers, or received before the invoice exists. Statuses and amounts due follow.
- **Client and carrier debts**, with totals per currency, the aged balance of the clients and a statement ready to send.
- **Partner view**: the season from the side of the partner who sells for several companies, with the trailers received and sold, what is left to pay and to collect, the customs, and the receipts, advances and refunds.
- **Attachments** on every record, and one merged PDF with all the documents of a file.
- **Excel reports** that follow the filters and print on A4: next step of each shipment, average price per kilo, proposed accounting entries.
- **Backups**, restore, and optional updates over the internet.

The illustrated user guide describes every page: [English](docs/Oudex_User_Guide_EN.pdf), [French](docs/Oudex_User_Guide_FR.pdf), [Arabic](docs/Oudex_User_Guide_AR.pdf). The program opens the one of its language.

## Install

Download `Oudex_Setup_<version>.exe` from the [releases page](https://github.com/OudexSA/Oudex/releases) and run it. Windows 10 (1809) or later, 64-bit.

Microsoft Excel is optional. With Excel, the PDF of an invoice is identical to its template; without it, the PDF has a simplified layout and the program says so.

The data are in `%APPDATA%\Oudex`. Computers that used the program under its former name keep `%APPDATA%\TradeManagerPro`.

## Run from the sources

Python 3.12 or later:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements_qt.txt
python main_qt.py
```

`Lancer_Oudex_Qt.bat` does the same with a double click.

### Try it with invented data

```powershell
python tools/make_demo_database.py C:\oudex_demo
$env:OUDEX_DATA = 'C:\oudex_demo'
python main_qt.py
```

This opens the program on 30 shipments, 20 invoices and their documents, without touching your own data.

### Keep a finished season

`OUDEX_DATA` names the folder that holds the data folder of the program (`Oudex`, or `TradeManagerPro` on computers that had an older version). With a copy of that folder on another disk, a small `.bat` file opens the old season beside the current one, each with its own data:

```bat
set "OUDEX_DATA=D:\Oudex season 2026"
start "" "C:\Program Files (x86)\Oudex\Oudex.exe"
```

Close Oudex before you copy the folder, with its `storage` folder. At its first start on the copy, the program links the documents to the files of the copy.

## Invoice templates

A template is an Excel workbook and a small `.json` file that says where each value goes. A company without a template of its own uses `Template_Standard`, filled with its address, tax numbers, bank details and logo. Adding a template needs no code: see [templates/README.md](templates/README.md) (in French).

`.gitignore` keeps the templates of real companies out of the repository, because they hold bank details.

## Build the installer

You need the packages of `requirements_qt.txt`, PyInstaller, and [Inno Setup 6](https://jrsoftware.org/isinfo.php):

```powershell
powershell -ExecutionPolicy Bypass -NoProfile -File .\build_installer.ps1
```

The installer is written to `installer_out`. The version comes from `manifest.json` (`app.version`); the script copies it into `app/version.py` and `Oudex.iss`. Nothing is downloaded unless you add `-InstallTools`.

`python tools/make_release.py` prepares a whole release in `release/<version>`: the sources, their ZIP, the installer and the SHA-256 sums. It stops if a file to publish holds a private value. On GitHub, a tag `v<version>` does the same and publishes the release ([release.yml](.github/workflows/release.yml)). Installed programs find the new version once a release with the tag `v<version>` holds this installer, under the same name.

## Updates and device tracking

The program looks for a new version in the releases of the repository named by `github_repository` in `manifest.json`. It sends nothing about you or your data; GitHub sees your IP address, as for any page. An installer is offered only when GitHub gives its SHA-256, which is checked before use. Empty the value to turn this off in your own copy.

Device tracking is **off**, and no other server is contacted. To use it, or an update server of your own, create `manifest.private.json` beside `manifest.json`. Git ignores it, the program reads it instead of the public one, and the build script ships it in an installer whose name ends with `_interne`: do not publish that installer.

```json
{
  "product": "Oudex",
  "manifest_version": 4,
  "github_repository": "OudexSA/Oudex",
  "update_manifest_url": "https://…/manifest.json",
  "contact": { "page": "https://…", "email": "…", "videos": "https://…" },
  "app": { "version": "4.8.2", "drive_file_id": "…", "filename": "Oudex_Setup_4.8.2.exe", "sha256": "…" },
  "telemetry": { "enabled": true, "webhook_url": "https://script.google.com/macros/s/…/exec", "token": "…", "heartbeat_interval_hours": 2 }
}
```

- `contact` is shown at the bottom of the sidebar, with a button for the videos.
- `update_manifest_url` is the address of the manifest that the installed programs read. It can also offer packs of data. When GitHub has a newer program, that one is offered. The files themselves are downloaded from Google Drive (`drive_file_id`) and checked against `sha256`. `require_signature`, `signer_subject_contains` and `signer_thumbprint` ask for a signed installer.
- Device tracking sends the name of the computer, the version of the program and of the data, and the open, close and update events to a Google Sheet, through [docs/google_apps_script_device_telemetry.gs](docs/google_apps_script_device_telemetry.gs). The user can turn it off in the settings. Tell the people concerned before you turn it on.

## Tests

```powershell
python -m unittest discover -s tests -v
```

They cover the business rules, every entry window, the exports, the restore, the updates, the four languages and the main window. They use temporary folders and never read your data or the network. GitHub runs them on Python 3.12 and 3.14 ([tests.yml](.github/workflows/tests.yml)).

## Structure

```text
main_qt.py                    start of the program
app/
  db.py                       database, migrations, backups, restore
  invoice_data.py             one invoice with everything printed on it
  invoice_templates.py        reads templates/ and chooses the template of a company
  invoice_template_export.py  Excel and PDF invoices
  attachment_bundle_export.py merged files
  client_account.py           what each client really owes, and the statement
  exporters.py, excel_report.py  what the Excel reports contain, and how they look
  liquidation_pdf.py, pdf_generator.py
  qt_ui/
    main_window.py, theme.py, palettes.py, i18n.py
    pages/  dialogs/  widgets/  models/
    services/                 business rules (repositories.py), updates, device tracking
templates/                    invoice templates
tests/                        unit tests
tools/                        demonstration data, user guides, pictures, licence notices, release
brand/                        logo and the pictures made from it
docs/                         user guides and their texts (guide/), pictures, script that receives the device tracking
build_installer.ps1, Oudex.iss
```

[PROJECT_MAP.md](PROJECT_MAP.md) describes the architecture and the business rules in detail. Read it before you change a calculation, and update it afterwards. `AGENTS.md` and `CLAUDE.md` point AI assistants to it.

## Contributing

Bug reports, translations, invoice templates and pull requests are welcome: [CONTRIBUTING.md](.github/CONTRIBUTING.md) helps you start in five minutes. Questions and ideas go to the [discussions](https://github.com/OudexSA/Oudex/discussions).

Never put real data in an issue or in a pull request: no database, no screenshot of real clients, no token, no `*.private.*` file.

## License

Copyright (C) 2026 Soheyb Aouadi

Oudex is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public License, version 3**, as published by the Free Software Foundation. It is distributed in the hope that it will be useful, but without any warranty. See [LICENSE.txt](LICENSE.txt).

The interface uses PySide6-Fluent-Widgets, which is under the GPLv3 for non-commercial use; its author asks for a commercial license otherwise. The licences of all the libraries are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
