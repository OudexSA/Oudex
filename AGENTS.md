# AGENTS.md

Read [PROJECT_MAP.md](./PROJECT_MAP.md) first before scanning the codebase.

## Mandatory workflow

1. Read `PROJECT_MAP.md`
2. Identify the exact module or business flow to change
3. Open only the relevant files
4. Avoid scanning the whole repository unless necessary
5. Update `PROJECT_MAP.md` after any structural or business-logic change

## Project entry points

- App entry: `main_qt.py`
- Main window: `app/qt_ui/main_window.py`
- Core business logic: `app/qt_ui/services/repositories.py`
- Database / migrations: `app/db.py`

## Important

- This project is actively modified by more than one agent.
- Preserve existing business logic unless the task explicitly changes it.
- Prefer targeted edits over broad refactors.
- Before changing accounting, shipment, liquidation, invoice, payment, update, or export logic, check the corresponding section in `PROJECT_MAP.md`.


## Validation after sensitive changes

- Run the relevant tests after changing payment status logic, telemetry behavior, or updater trust checks
- If public-facing repository behavior changed, update `README.md` as well as `PROJECT_MAP.md`
- Keep `LICENSE.txt`, screenshots, and public security notes aligned with the current repository state
- Write every change that a user or a developer can notice in `CHANGELOG.md`
- This repository is public. Real addresses, tokens, bank details, company templates and data stay in files that `.gitignore` leaves out (`*.private.*`, `templates/Template_*`, `/storage/`, `/pics/`); `tests/test_release.py` checks it
