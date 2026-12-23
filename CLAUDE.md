See @PROJECT_MAP.md first.

## Mandatory workflow

- Read `PROJECT_MAP.md` before making changes
- Open only the files relevant to the requested task
- Avoid scanning the full repository unless necessary
- Update `PROJECT_MAP.md` after any structural or business-logic change

## Main entry points

- `main_qt.py`
- `app/qt_ui/main_window.py`
- `app/qt_ui/services/repositories.py`
- `app/db.py`


## Validation

- Run the relevant tests after changes in payments, telemetry, or updater logic
- Update `README.md` when the public-facing repository description or documented behavior changes
- Write every change that a user or a developer can notice in `CHANGELOG.md`
- This repository is public. Real addresses, tokens, bank details, company templates and data stay in files that `.gitignore` leaves out (`*.private.*`, `templates/Template_*`, `/storage/`, `/pics/`); `tests/test_release.py` checks it
