"""The invoice templates, and which one a company's invoices are printed on.

A template is two files with the same name in a ``templates`` folder: an Excel workbook with
the letterhead, the bank details and the layout, and a JSON file that says which cells to fill
in. The program brings its own folder. The ``templates`` folder of the user's data directory is
read as well, and a template found there replaces the program's one with the same code.
``templates/README.md`` explains the JSON file.

A letterhead shows one company's name and bank account, so it is only ever used for that
company, which is recognised by its name or its tax number (NIF). A company without a
letterhead gets the standard model, filled in from its own record.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

STANDARD_CODE = 'STANDARD'

# What a template can print, besides the invoice lines and the total.
FIELDS = (
    'number', 'date', 'object', 'trailer', 'currency',
    'recipient_name', 'recipient_address_1', 'recipient_address_2', 'recipient_city', 'recipient_tax_id',
    'company_name', 'company_address', 'company_tax_id', 'company_register',
    'bank_heading', 'bank_name', 'bank_account', 'bank_swift',
)
LINE_COLUMNS = ('description', 'unit', 'quantity', 'unit_price', 'amount')

_LEGAL_FORMS = {'EURL', 'GIE', 'LLC', 'LTD', 'SA', 'SARL', 'SAS', 'SL', 'SLU', 'SNC', 'SPA', 'SRL', 'SUARL'}
_CELL = re.compile(r'[A-Z]{1,3}[1-9]\d{0,5}')
_RANGE = re.compile(rf'{_CELL.pattern}(:{_CELL.pattern})?')


@dataclass(frozen=True)
class InvoiceTemplate:
    code: str
    workbook: str
    sheet: str
    cells: dict[str, str]
    lines: dict[str, Any]
    total: str
    total_label: str = ''
    aliases: tuple[str, ...] = ()
    companies: tuple[str, ...] = ()
    tax_ids: tuple[str, ...] = ()
    designation: str = ''
    lump_sum_designation: str = ''
    default_object: str = ''
    fixed_texts: dict[str, str] = field(default_factory=dict)
    centered: tuple[str, ...] = ()
    currency_cells: tuple[str, ...] = ()
    logo: dict[str, Any] = field(default_factory=dict)

    @property
    def is_letterhead(self) -> bool:
        return bool(self.companies or self.tax_ids)

    @property
    def label(self) -> str:
        return f"{self.code} ({', '.join(self.companies)})" if self.companies else self.code

    def answers_to(self, code: str) -> bool:
        return _squeeze(code) in {_squeeze(name) for name in (self.code, *self.aliases)}

    def belongs_to(self, company: dict[str, Any]) -> bool:
        tax_id = _squeeze(company.get('nif'))
        return (
            company_key(company.get('name')) in {company_key(name) for name in self.companies} - {''}
            or bool(tax_id) and tax_id in {_squeeze(value) for value in self.tax_ids}
        )


def _squeeze(value: Any) -> str:
    """Letters and digits only, in capitals and without accents."""
    plain = unicodedata.normalize('NFKD', str(value or ''))
    return ''.join(char for char in plain if char.isalnum()).upper()


def company_key(name: Any) -> str:
    """The same for "ATLAS S.A", "Atlas SA" and "ATLAS"."""
    words = [_squeeze(word) for word in re.split(r'[\s\-_,/()]+', str(name or ''))]
    words = [word for word in words if word]
    while len(words) > 1 and words[-1] in _LEGAL_FORMS:
        words.pop()
    return ''.join(words)


def read_template(path: str | os.PathLike) -> InvoiceTemplate:
    """Read a JSON description; the message of a ValueError says what to correct in it."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except ValueError as exc:
        raise ValueError(f'fichier JSON illisible ({exc})') from exc
    missing = [key for key in ('code', 'workbook', 'sheet', 'cells', 'lines', 'total') if not data.get(key)]
    if missing:
        raise ValueError(f"champs manquants : {', '.join(missing)}")
    workbook = path.parent / data['workbook']
    if not workbook.is_file():
        raise ValueError(f"classeur introuvable : {data['workbook']}")

    lines = data['lines']
    absent = [key for key in ('first_row', *LINE_COLUMNS) if not lines.get(key)]
    if absent:
        raise ValueError(f"lignes : champs manquants : {', '.join(absent)}")
    lines = {**lines, 'first_row': int(lines['first_row']), 'last_row': int(lines.get('last_row') or lines['first_row'])}

    references = [
        *data['cells'], *data.get('fixed_texts', {}), *data.get('centered', ()),
        *data.get('currency_cells', ()), data['total'], *filter(None, [data.get('total_label')]),
        *(f"{lines[key]}{lines['first_row']}" for key in LINE_COLUMNS),
    ]
    wrong = [ref for ref in references if not _RANGE.fullmatch(str(ref))]
    if wrong:
        raise ValueError(f"cellules inconnues : {', '.join(map(str, wrong))}")
    unknown = {name for pattern in data['cells'].values() for name in re.findall(r'\{(\w*)\}', pattern)} - set(FIELDS)
    if unknown:
        raise ValueError(f"informations inconnues : {', '.join(sorted(unknown))}")

    known = {
        key: tuple(value) if isinstance(value, list) else value
        for key, value in data.items() if key in InvoiceTemplate.__dataclass_fields__
    }
    return InvoiceTemplate(**{**known, 'code': str(data['code']).strip().upper(), 'workbook': str(workbook), 'lines': lines})


def program_folder(db) -> Path:
    return Path(db.base_dir) / 'templates'


def user_folder(db) -> Path:
    return Path(db.user_data_dir) / 'templates'


def load_templates(db) -> tuple[list[InvoiceTemplate], list[str]]:
    """The usable templates, and one sentence for each description that cannot be used."""
    found: dict[str, InvoiceTemplate] = {}
    problems = []
    for folder in (program_folder(db), user_folder(db)):
        for path in sorted(folder.glob('*.json')):
            try:
                template = read_template(path)
            except (ValueError, TypeError, AttributeError, OSError) as exc:
                problems.append(f'{path.name} : {exc}')
            else:
                found[template.code] = template
    return sorted(found.values(), key=lambda template: (template.code != STANDARD_CODE, template.code)), problems


def template_for_company(company: dict[str, Any], templates: list[InvoiceTemplate]) -> InvoiceTemplate:
    """The template chosen in the company's record, unless it is another company's letterhead."""
    code = str(company.get('invoice_template') or '').strip()
    chosen = next((template for template in templates if code and template.answers_to(code)), None)
    if chosen and (not chosen.is_letterhead or chosen.belongs_to(company)):
        return chosen
    own = next((template for template in templates if template.belongs_to(company)), None)
    standard = next((template for template in templates if template.code == STANDARD_CODE), None)
    if own or standard:
        return own or standard
    raise FileNotFoundError('Modèle de facture standard introuvable (Template_Standard.json).')
