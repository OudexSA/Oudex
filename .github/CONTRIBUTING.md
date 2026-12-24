# Contributing to Oudex

Every kind of help counts: a bug report, a better translation, an invoice template, a test, a feature.

## Start in five minutes

```powershell
git clone https://github.com/OudexSA/Oudex.git
cd Oudex
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements_qt.txt
python tools/make_demo_database.py C:\oudex_demo
$env:OUDEX_DATA = 'C:\oudex_demo'
python main_qt.py
```

The program opens on invented shipments, invoices and payments. Your own data are never touched.

## Before a pull request

1. Read the part of [PROJECT_MAP.md](../PROJECT_MAP.md) about what you change: it explains the business rules.
2. Run the tests: `python -m unittest discover -s tests`. Add one that fails without your change.
3. Run `ruff check app tests tools main_qt.py validate_qt_migration.py --target-version py312 --ignore E702,E402`.
4. Give every new text in the four languages, in `app/qt_ui/i18n.py`. If you do not speak one of them, say so in the pull request and someone will help.

## Good places to begin

- Correct or improve a text in Spanish or Arabic.
- Add a language: the texts are in one file, and a test names those that are missing.
- Make an invoice template for your country: no code needed, see [templates/README.md](../templates/README.md).

Never put real data in an issue or a pull request.
