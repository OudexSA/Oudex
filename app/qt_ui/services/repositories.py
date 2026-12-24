from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.db import EPS_PAYMENT, now_iso, today_ymd
from app.logger import log_exception
from app.numbers import parse_number


def _f(value: Any) -> float:
    try:
        return float(value or 0)
    except Exception:
        return 0.0


def money(value: Any) -> str:
    try:
        return f"{float(value or 0):,.2f}".replace(',', ' ')
    except Exception:
        return '0.00'


def safe_str(value: Any) -> str:
    return '' if value is None else str(value)


def _search_blob(*values: Any) -> str:
    parts: list[str] = []
    for value in values:
        text = safe_str(value).strip()
        if text:
            parts.append(text)
    return ' '.join(parts)


def _normalized_token(value: Any) -> str:
    return safe_str(value).strip().casefold()


def money_totals(records: list[dict[str, Any]], key: str) -> str:
    """Total of a column. Amounts in different currencies are never added together."""
    totals: dict[str, float] = {}
    for record in records:
        code = safe_str(record.get('currency')).strip()
        totals[code] = totals.get(code, 0.0) + float(record.get(key) or 0)
    if set(totals) <= {'', 'EUR'}:
        return money(sum(totals.values()))
    return ' | '.join(f'{money(total)} {code}'.strip() for code, total in sorted(totals.items()))


def _is_all_token(value: Any) -> bool:
    return _normalized_token(value) in {
        '',
        'toutes',
        'tous',
        'all',
        'todos',
        'todas',
        'todo',
        'toda',
        'الكل',
        'الكلّ',
        'جميع',
        'الجميع',
    }


def _payment_status_filter_kind(value: Any) -> str:
    token = _normalized_token(value)
    if _is_all_token(token):
        return ''
    if any(marker in token for marker in ('non', 'unpaid', 'no pagad', 'ouverte', 'open', '\u063a\u064a\u0631', '\u0645\u0641\u062a\u0648\u062d')):
        return 'unpaid'
    if any(marker in token for marker in ('pay', 'paid', 'pagad', 'sold', '\u0645\u062f\u0641\u0648\u0639', '\u0645\u0633\u062f\u062f')):
        return 'paid'
    return ''


def _natural_sort_key(value: Any) -> tuple:
    s = safe_str(value).strip().upper()
    parts = re.split(r'(\d+)', s)
    out: list[tuple[int, Any]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            out.append((0, int(part)))
        else:
            out.append((1, part))
    return tuple(out)


def _sorted_unique_strings(values: list[Any], *, keep_first: list[str] | None = None) -> list[str]:
    keep_first = [safe_str(v).strip() for v in (keep_first or []) if safe_str(v).strip()]
    seen: set[str] = set()
    ordered_first: list[str] = []
    for value in keep_first:
        if value not in seen:
            seen.add(value)
            ordered_first.append(value)

    rest: list[str] = []
    for value in values or []:
        text = safe_str(value).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        rest.append(text)

    rest.sort(key=_natural_sort_key)
    return ordered_first + rest


_LEGACY_ATTACHMENT_DOC_TYPE_ALIASES: dict[tuple[str, str], str] = {
    ('customs_clearance', 'GENERIC'): 'FACTURE_DOUANE',
    ('partner_liquidation', 'GENERIC'): 'PDF_PARTENAIRE',
}


def _normalized_attachment_doc_type(entity_type: Any, doc_type: Any) -> str:
    entity_key = safe_str(entity_type).strip().lower()
    code = safe_str(doc_type).strip().upper()
    if not code:
        return 'AUTRE'
    alias = _LEGACY_ATTACHMENT_DOC_TYPE_ALIASES.get((entity_key, code))
    if alias:
        return alias
    if code == 'GENERIC':
        return 'AUTRE'
    return code


def _compact_invoice_refs(values: list[Any]) -> str:
    refs = [safe_str(value).strip() for value in values if safe_str(value).strip()]
    deduped: list[str] = []
    seen: set[str] = set()
    for ref in refs:
        if ref in seen:
            continue
        seen.add(ref)
        deduped.append(ref)
    if not deduped:
        return ''
    if len(deduped) == 1:
        return deduped[0]

    parsed: list[tuple[str, str, str]] = []
    special = [re.match(r'^(.*?N[°º]?)(\d+)(.*)$', ref, flags=re.IGNORECASE) for ref in deduped]
    if all(special):
        special_parsed = [(match.group(1), match.group(2), match.group(3)) for match in special if match]
        prefixes = {prefix for prefix, _number, _suffix in special_parsed}
        suffixes = {suffix for _prefix, _number, suffix in special_parsed}
        if len(prefixes) == 1 and len(suffixes) == 1:
            prefix = special_parsed[0][0]
            suffix = special_parsed[0][2]
            numbers = ','.join(number for _prefix, number, _suffix in special_parsed)
            return f'{prefix}{numbers}{suffix}'

    for ref in deduped:
        match = re.match(r'^(.*?)(\d+)([^0-9]*)$', ref)
        if not match:
            return ' / '.join(deduped)
        parsed.append((match.group(1), match.group(2), match.group(3)))

    prefixes = {prefix for prefix, _number, _suffix in parsed}
    suffixes = {suffix for _prefix, _number, suffix in parsed}
    if len(prefixes) == 1 and len(suffixes) == 1:
        prefix = parsed[0][0]
        suffix = parsed[0][2]
        numbers = ','.join(number for _prefix, number, _suffix in parsed)
        return f'{prefix}{numbers}{suffix}'
    return ' / '.join(deduped)


def _payment_kind_label(kind: Any) -> str:
    code = safe_str(kind).strip().upper() or 'INVOICE'
    if code == 'ADVANCE':
        return 'Paiement multiple / acompte'
    if code == 'UNASSIGNED':
        return 'Virement non affecté'
    return 'Paiement facture unique'


def _default_invoice_description(*, advance: bool = False) -> str:
    return 'Avance sur vente de pasteques' if advance else 'Vente de pasteques'


class Repository:
    def __init__(self, db):
        self.db = db

    # ------------------------------------------------------------------
    # Generic helpers / maps
    # ------------------------------------------------------------------
    def _to_float(self, value: Any) -> float | None:
        try:
            if value is None or isinstance(value, str):
                return parse_number(value)
            return float(value)
        except Exception:
            return None

    def _to_int(self, value: Any) -> int | None:
        try:
            return int(self._to_float(value))
        except Exception:
            return None

    def _typed_number(self, value: Any, label: str, decimals: int = 2) -> float | None:
        """Number typed in a text field, None when blank.

        A text that is not a number is refused: ignoring it would save the
        record without the value the user typed.
        """
        if not isinstance(value, str):
            return self._to_float(value)
        try:
            return parse_number(value, decimals)
        except ValueError as exc:
            raise ValueError(f'{label} : {exc}') from None

    @staticmethod
    def _typed_date(value: Any, label: str) -> str | None:
        """Date typed in a text field, returned as AAAA-MM-JJ, None when blank."""
        text = safe_str(value).strip()
        if not text:
            return None
        for pattern in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y'):
            try:
                return datetime.strptime(text, pattern).date().isoformat()
            except ValueError:
                continue
        raise ValueError(f"{label} : « {text} » n'est pas une date valide (AAAA-MM-JJ ou JJ/MM/AAAA).")

    def _normalize_id_list(self, values: Any) -> list[int]:
        out: list[int] = []
        seen: set[int] = set()
        for raw in values or []:
            item = self._to_int(raw)
            if not item or item in seen:
                continue
            seen.add(int(item))
            out.append(int(item))
        return out

    def _editable_row(self, table: str, record_id: Any, missing: str) -> dict[str, Any]:
        """Stored values of the record being edited.

        A record deleted meanwhile (stale list, second window) is refused:
        saving it would silently bring it back.
        """
        rid = self._to_int(record_id)
        row = self.db.one(f"SELECT * FROM {table} WHERE id=? AND IFNULL(active,1)=1", (int(rid),)) if rid else None
        if not row:
            raise ValueError(missing)
        return dict(row)

    def _reference_id(self, table: str, column: str, text: Any, active: dict[str, int], current_id: Any = None) -> int | None:
        """Id of a name picked in a form.

        Forms list active values only, but the value a record already points to
        stays valid when it is edited, even if it was archived since.
        """
        wanted = safe_str(text).strip()
        if not wanted:
            return None
        rid = self._to_int(current_id)
        if rid:
            row = self.db.one(f"SELECT {column} AS value FROM {table} WHERE id=?", (int(rid),))
            if row and safe_str(row['value']).strip() == wanted:
                return int(rid)
        return active.get(wanted)

    def _run_derived(self, label: str, action, *args: Any) -> None:
        """Run a recalculation that follows a save.

        The saved record is valid by itself: if the recalculation fails, only
        its own changes are undone and the error goes to the log.
        """
        try:
            with self.db.transaction():
                action(*args)
        except Exception as exc:
            log_exception(f'{label}{args}', exc)

    def _refuse_if_used(self, subject: str, uses: list[tuple[str, int]]) -> None:
        """Refuse a deletion that would leave other active records orphaned."""
        found = [f"{label} : {int(count)}" for label, count in uses if int(count or 0) > 0]
        if found:
            raise ValueError(
                f"Suppression impossible : {subject} est encore utilisée ({', '.join(found)}). "
                "Supprimez d'abord ces éléments."
            )

    def _lookup_map(self, sql: str, key: str = 'name', value: str = 'id') -> dict[str, int]:
        rows: list[tuple[str, int]] = []
        for r in self.db.q(sql):
            try:
                rows.append((safe_str(r[key]).strip(), int(r[value])))
            except Exception:
                continue
        rows.sort(key=lambda item: _natural_sort_key(item[0]))
        out: dict[str, int] = {}
        for name, record_id in rows:
            if not name:
                continue
            out[name] = record_id
        return out

    def table_has_column(self, table: str, column: str) -> bool:
        try:
            return column in set(self.db.table_columns(table))
        except Exception:
            return False

    def active_company_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, name FROM companies WHERE IFNULL(active,1)=1 ORDER BY name")

    def active_status_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, label AS name FROM shipment_statuses WHERE IFNULL(active,1)=1 ORDER BY label")

    def active_invoice_status_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, label AS name FROM invoice_statuses WHERE IFNULL(active,1)=1 ORDER BY label")

    def active_currency_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, code AS name FROM currencies WHERE IFNULL(active,1)=1 ORDER BY code")

    def active_brand_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, label AS name FROM brands WHERE IFNULL(active,1)=1 ORDER BY label")

    def active_payment_method_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, label AS name FROM payment_methods WHERE IFNULL(active,1)=1 ORDER BY label")

    def active_expense_category_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, label AS name FROM expense_categories WHERE IFNULL(active,1)=1 ORDER BY label")

    def active_clients_map(self, partner_only: bool | None = None) -> dict[str, int]:
        where = ["IFNULL(active,1)=1"]
        if partner_only is True:
            where.append("(IFNULL(is_partner,0)=1 OR LOWER(IFNULL(role,''))='partner')")
        elif partner_only is False:
            where.append("NOT (IFNULL(is_partner,0)=1 OR LOWER(IFNULL(role,''))='partner')")
        sql = f"SELECT id, name FROM clients WHERE {' AND '.join(where)} ORDER BY name"
        return self._lookup_map(sql)

    def active_supplier_map(self, transport_only: bool = False) -> dict[str, int]:
        sql = "SELECT id, name FROM suppliers WHERE IFNULL(active,1)=1"
        if transport_only:
            sql += " AND (LOWER(IFNULL(category,'')) LIKE '%trans%' OR category_id IN (SELECT id FROM supplier_categories WHERE LOWER(IFNULL(label,'')) LIKE '%trans%'))"
        sql += " ORDER BY name"
        return self._lookup_map(sql)

    def active_transporter_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, name FROM transporters WHERE IFNULL(active,1)=1 ORDER BY name")

    def active_dossier_map(self) -> dict[str, int]:
        return self._lookup_map("SELECT id, reference AS name FROM dossiers WHERE IFNULL(active,1)=1 ORDER BY id DESC")

    def _first_active_currency_id(self) -> int:
        return int(self.db.val("SELECT id FROM currencies WHERE IFNULL(active,1)=1 ORDER BY id LIMIT 1") or 1)

    def _non_paid_invoice_status_id(self) -> int:
        sid = self.db.val("SELECT id FROM invoice_statuses WHERE label=?", ('Non Payée',))
        if sid:
            return int(sid)
        try:
            return int(self.db.exec("INSERT INTO invoice_statuses(label,created_at,active) VALUES(?,?,1)", ('Non Payée', now_iso())))
        except Exception:
            return int(self.db.exec("INSERT INTO invoice_statuses(label) VALUES(?)", ('Non Payée',)))

    def _invoice_status_id(self, label: str) -> int:
        wanted = safe_str(label).strip() or 'Non Payée'
        sid = self.db.val("SELECT id FROM invoice_statuses WHERE label=?", (wanted,))
        if sid:
            return int(sid)
        try:
            return int(self.db.exec("INSERT INTO invoice_statuses(label,created_at,active) VALUES(?,?,1)", (wanted, now_iso())))
        except Exception:
            return int(self.db.exec("INSERT INTO invoice_statuses(label) VALUES(?)", (wanted,)))

    def _payment_related_invoice_ids(self, payment_id: int | None) -> list[int]:
        pid = self._to_int(payment_id)
        if not pid:
            return []
        found: set[int] = set()
        direct = self.db.val("SELECT invoice_id FROM payments WHERE id=?", (int(pid),))
        direct_id = self._to_int(direct)
        if direct_id:
            found.add(int(direct_id))
        for row in self.db.q(
            "SELECT invoice_id FROM client_payment_allocations WHERE payment_id=? AND IFNULL(active,1)=1 AND invoice_id IS NOT NULL",
            (int(pid),),
        ):
            iid = self._to_int(row['invoice_id'])
            if iid:
                found.add(int(iid))
        return sorted(found)

    def _payment_liquidations_by_shipment(self, payment_id: int | None) -> dict[int, int]:
        """Liquidation each remorque of a stored payment is tied to, while it is still valid."""
        if not payment_id:
            return {}
        return {
            int(r['shipment_id']): int(r['liquidation_id'])
            for r in self.db.q(
                """
                SELECT a.shipment_id, a.liquidation_id
                  FROM client_payment_allocations a
                  JOIN partner_liquidations pl ON pl.id=a.liquidation_id AND pl.shipment_id=a.shipment_id
                 WHERE a.payment_id=? AND IFNULL(a.active,1)=1 AND IFNULL(pl.active,1)=1
                """,
                (int(payment_id),),
            )
        }

    def _unique_active_liquidation_id_for_shipment(self, shipment_id: int | None) -> int | None:
        sid = self._to_int(shipment_id)
        if not sid:
            return None
        rows = self.db.q(
            """
            SELECT id
              FROM partner_liquidations
             WHERE shipment_id=? AND IFNULL(active,1)=1
             ORDER BY id
            """,
            (int(sid),),
        )
        if len(rows) != 1:
            return None
        return int(rows[0]['id'])

    def _liquidation_ids_for_invoice_coverage(self, invoice_id: int | None) -> list[int]:
        iid = self._to_int(invoice_id)
        if not iid:
            return []
        try:
            rows = self.db.q(
                """
                SELECT DISTINCT liquidation_id
                  FROM v_liquidation_invoice_coverage
                 WHERE invoice_id=?
                 ORDER BY liquidation_id
                """,
                (int(iid),),
            )
            out = [int(row['liquidation_id']) for row in rows if self._to_int(row['liquidation_id'])]
            return out
        except Exception:
            return []

    def _unique_liquidation_id_for_invoice(self, invoice_id: int | None) -> int | None:
        ids = self._liquidation_ids_for_invoice_coverage(invoice_id)
        if len(ids) != 1:
            return None
        return int(ids[0])

    def _sync_invoice_payment_status(self, invoice_id: int | None) -> None:
        iid = self._to_int(invoice_id)
        if not iid:
            return
        row = self.db.one("SELECT IFNULL(total_ttc,0) AS total_ttc FROM invoices WHERE id=? AND IFNULL(active,1)=1", (int(iid),))
        if not row:
            return
        total = float(row['total_ttc'] or 0)
        due = float(self.db.get_invoice_due(int(iid)))
        paid = max(0.0, total - due)
        status_tolerance = max(EPS_PAYMENT, 3.0)

        # Do not treat a small invoice as paid unless at least one payment
        # exists or the remaining due is truly negligible. This avoids
        # classifying invoices <= 3.00 as paid when no payment exists yet.
        if due <= EPS_PAYMENT:
            status_label = 'Payée'
        elif paid > EPS_PAYMENT and due <= status_tolerance:
            status_label = 'Payée'
        elif paid > EPS_PAYMENT and due + status_tolerance < total:
            status_label = 'Partielle'
        else:
            status_label = 'Non Payée'
        self.db.exec(
            "UPDATE invoices SET status_id=?, updated_at=? WHERE id=?",
            (int(self._invoice_status_id(status_label)), now_iso(), int(iid)),
        )

    def _partner_of_shipments(self, shipment_ids: list[int]) -> int | None:
        """Partner behind shipments: the one of their liquidation, else their own.

        A shipment to a direct client repeats this client in partner_id, so only
        records marked as partners count.
        """
        for shipment_id in shipment_ids:
            partner_id = self._to_int(self.db.val(
                """
                SELECT c.id
                  FROM shipments s
                  LEFT JOIN partner_liquidations pl ON pl.shipment_id=s.id AND IFNULL(pl.active,1)=1
                  JOIN clients c ON c.id IN (pl.partner_id, s.partner_id) AND IFNULL(c.is_partner,0)=1
                 WHERE s.id=? AND IFNULL(s.active,1)=1
                 ORDER BY CASE WHEN c.id=pl.partner_id THEN 0 ELSE 1 END, pl.id
                 LIMIT 1
                """,
                (int(shipment_id),),
            ))
            if partner_id:
                return partner_id
        return None

    def _invoice_has_payment(self, invoice_id: int) -> bool:
        return bool(self.db.val(
            """
            SELECT EXISTS(
                       SELECT 1 FROM payments p
                        WHERE p.invoice_id=? AND IFNULL(p.active,1)=1
                   )
                OR EXISTS(
                       SELECT 1
                         FROM client_payment_allocations a
                         JOIN payments p ON p.id=a.payment_id
                        WHERE a.invoice_id=? AND IFNULL(a.active,1)=1 AND IFNULL(p.active,1)=1
                   )
            """,
            (int(invoice_id), int(invoice_id)),
        ))

    def _payment_share_on_invoice(self, payment_id: int, invoice_id: int) -> float:
        """What a stored payment already covers on an invoice, as get_invoice_due counts it."""
        direct = self.db.val(
            """
            SELECT ROUND(IFNULL(SUM(p.amount),0),2) FROM payments p
             WHERE p.id=? AND p.invoice_id=? AND IFNULL(p.active,1)=1
               AND (IFNULL(p.payment_kind,'INVOICE')='INVOICE'
                    OR (p.payment_kind='ADVANCE' AND NOT EXISTS (
                           SELECT 1 FROM client_payment_allocations x
                            WHERE x.payment_id=p.id AND x.invoice_id IS NOT NULL AND IFNULL(x.active,1)=1)))
            """,
            (int(payment_id), int(invoice_id)),
        )
        allocated = self.db.val(
            """
            SELECT ROUND(IFNULL(SUM(a.amount),0),2)
              FROM client_payment_allocations a
              JOIN payments p ON p.id=a.payment_id
             WHERE a.payment_id=? AND a.invoice_id=? AND IFNULL(a.active,1)=1 AND IFNULL(p.active,1)=1
            """,
            (int(payment_id), int(invoice_id)),
        )
        return float(direct or 0.0) + float(allocated or 0.0)

    def _require_payable_invoice(self, invoice_id: int, currency_id: int) -> None:
        """An amount can only settle an active invoice of the same currency."""
        row = self.db.one(
            """
            SELECT i.currency_id, IFNULL(i.invoice_no,'') AS invoice_no, IFNULL(cu.code,'') AS code
              FROM invoices i
              LEFT JOIN currencies cu ON cu.id=i.currency_id
             WHERE i.id=? AND IFNULL(i.active,1)=1
            """,
            (int(invoice_id),),
        )
        if not row:
            raise ValueError('Facture introuvable ou supprimée.')
        if row['currency_id'] and int(row['currency_id']) != int(currency_id):
            raise ValueError(
                f"La devise du paiement doit être celle de la facture {safe_str(row['invoice_no']).strip()} ({safe_str(row['code']).strip()})."
            )

    def _require_payable_shipment(self, shipment_id: int, currency_id: int) -> None:
        if not self.db.one("SELECT id FROM shipments WHERE id=? AND IFNULL(active,1)=1", (int(shipment_id),)):
            raise ValueError('Expédition introuvable ou supprimée.')
        other = self.db.one(
            """
            SELECT IFNULL(cu.code,'') AS code, IFNULL(s.trailer_no,'') AS trailer_no
              FROM partner_liquidations pl
              JOIN shipments s ON s.id=pl.shipment_id
              LEFT JOIN currencies cu ON cu.id=pl.currency_id
             WHERE pl.shipment_id=? AND IFNULL(pl.active,1)=1
               AND pl.currency_id IS NOT NULL AND pl.currency_id<>?
             LIMIT 1
            """,
            (int(shipment_id), int(currency_id)),
        )
        if other:
            raise ValueError(
                f"La devise du paiement doit être celle de la liquidation de la remorque {safe_str(other['trailer_no']).strip()} ({safe_str(other['code']).strip()})."
            )

    def sync_all_invoice_payment_statuses(self) -> int:
        rows = self.db.q("SELECT id FROM invoices WHERE IFNULL(active,1)=1 ORDER BY id")
        synced = 0
        for row in rows:
            invoice_id = self._to_int(row['id'])
            if not invoice_id:
                continue
            self._sync_invoice_payment_status(int(invoice_id))
            synced += 1
        return synced

    def _proportional_invoice_allocations(self, amount: float, invoice_weights: list[tuple[int, float]]) -> list[tuple[int, float]]:
        cleaned: list[tuple[int, int, float]] = []
        for raw_invoice_id, raw_weight in invoice_weights or []:
            invoice_id = self._to_int(raw_invoice_id)
            weight = float(raw_weight or 0.0)
            if not invoice_id or weight <= EPS_PAYMENT:
                continue
            cleaned.append((int(invoice_id), max(int(round(weight * 100)), 0), weight))
        if float(amount or 0.0) <= EPS_PAYMENT or not cleaned:
            return []
        target_cents = max(int(round(float(amount or 0.0) * 100)), 0)
        total_weight = sum(weight for _iid, _cents, weight in cleaned)
        if total_weight <= EPS_PAYMENT:
            return []
        due_total_cents = sum(cents for _iid, cents, _weight in cleaned)
        if target_cents >= due_total_cents:
            return [(invoice_id, cents / 100.0) for invoice_id, cents, _weight in cleaned if cents > 0]

        rows: list[list[float | int]] = []
        used_cents = 0
        for invoice_id, max_cents, weight in cleaned:
            raw_cents = (target_cents * weight) / total_weight
            base_cents = min(int(raw_cents), max_cents)
            rows.append([invoice_id, max_cents, base_cents, raw_cents - int(raw_cents)])
            used_cents += base_cents

        remaining = max(target_cents - used_cents, 0)
        for entry in sorted(rows, key=lambda item: (-float(item[3]), -int(item[1]), int(item[0]))):
            if remaining <= 0:
                break
            capacity = max(int(entry[1]) - int(entry[2]), 0)
            if capacity <= 0:
                continue
            entry[2] = int(entry[2]) + 1
            remaining -= 1

        return [(int(invoice_id), int(cents) / 100.0) for invoice_id, _max_cents, cents, _frac in rows if int(cents) > 0]

    def _apply_invoice_allocations_to_payment(
        self,
        payment_id: int,
        amount: float,
        invoice_ids: list[int],
        *,
        created_at: str | None = None,
    ) -> list[int]:
        normalized_ids = self._normalize_id_list(invoice_ids)
        if not normalized_ids:
            return []
        placeholders = ','.join('?' for _ in normalized_ids)
        rows = self.db.q(
            f"""
            SELECT id, ROUND(IFNULL(total_ttc,0),2) AS total_ttc
              FROM invoices
             WHERE IFNULL(active,1)=1 AND id IN ({placeholders})
            """,
            tuple(normalized_ids),
        )
        weight_map = {int(row['id']): float(row['total_ttc'] or 0.0) for row in rows}
        allocations = self._proportional_invoice_allocations(
            float(amount or 0.0),
            [(iid, weight_map.get(int(iid), 0.0)) for iid in normalized_ids],
        )
        stamp = safe_str(created_at).strip() or now_iso()
        affected: list[int] = []
        for invoice_id, alloc_amount in allocations:
            liquidation_id = self._unique_liquidation_id_for_invoice(invoice_id)
            self.db.exec(
                "INSERT INTO client_payment_allocations(payment_id, invoice_id, shipment_id, liquidation_id, amount, created_at, active) VALUES(?,?,?,?,?,?,1)",
                (int(payment_id), int(invoice_id), None, liquidation_id, float(alloc_amount), stamp),
            )
            affected.append(int(invoice_id))
        return affected

    def _grouped_invoice_payment_repair_context(self, payment_id: int) -> dict[str, Any]:
        payment = self.db.one(
            """
            SELECT p.id, p.invoice_id, IFNULL(p.payment_kind,'INVOICE') AS payment_kind,
                   ROUND(IFNULL(p.amount,0),2) AS amount, IFNULL(p.active,1) AS active,
                   IFNULL(i.invoice_no,'') AS invoice_no, IFNULL(i.company_id,0) AS company_id,
                   IFNULL(i.shipment_id,0) AS shipment_id
              FROM payments p
              LEFT JOIN invoices i ON i.id=p.invoice_id
             WHERE p.id=?
            """,
            (int(payment_id),),
        )
        if not payment or not int(payment['active'] or 0):
            raise ValueError('Paiement introuvable.')
        if safe_str(payment['payment_kind']).upper() != 'INVOICE' or not self._to_int(payment['invoice_id']):
            raise ValueError("Le correctif s'applique uniquement à un paiement facture unique.")

        source_invoice_id = int(payment['invoice_id'])
        shipment_ids: list[int] = []
        for raw in [payment['shipment_id']] + [row['shipment_id'] for row in self.db.q(
            "SELECT shipment_id FROM invoice_shipment_links WHERE invoice_id=? AND IFNULL(active,1)=1 ORDER BY id",
            (source_invoice_id,),
        )]:
            sid = self._to_int(raw)
            if sid and sid not in shipment_ids:
                shipment_ids.append(int(sid))
        if len(shipment_ids) < 2:
            raise ValueError("Cette facture n'est pas une facture groupée sur plusieurs remorques.")

        placeholders = ','.join('?' for _ in shipment_ids)
        target_rows = self.db.q(
            f"""
            SELECT i.id, i.shipment_id, IFNULL(i.invoice_no,'') AS invoice_no,
                   ROUND(IFNULL(i.total_ttc,0),2) AS total_ttc, IFNULL(i.date,'') AS date,
                   (
                       SELECT COUNT(DISTINCT isl.shipment_id)
                         FROM invoice_shipment_links isl
                        WHERE isl.invoice_id=i.id AND IFNULL(isl.active,1)=1
                   ) AS link_count
              FROM invoices i
             WHERE IFNULL(i.active,1)=1
               AND i.id<>?
               AND IFNULL(i.company_id,0)=?
               AND i.shipment_id IN ({placeholders})
             ORDER BY i.shipment_id ASC,
                      CASE WHEN (
                           SELECT COUNT(DISTINCT isl2.shipment_id)
                             FROM invoice_shipment_links isl2
                            WHERE isl2.invoice_id=i.id AND IFNULL(isl2.active,1)=1
                      ) <= 1 THEN 0 ELSE 1 END,
                      IFNULL(i.date,'') ASC,
                      i.id ASC
            """,
            (source_invoice_id, int(payment['company_id'] or 0), *shipment_ids),
        )
        chosen_by_shipment: dict[int, dict[str, Any]] = {}
        for row in target_rows:
            sid = int(row['shipment_id'])
            if sid not in chosen_by_shipment:
                chosen_by_shipment[sid] = dict(row)
        if len(chosen_by_shipment) != len(shipment_ids):
            missing = [sid for sid in shipment_ids if sid not in chosen_by_shipment]
            raise ValueError(f"Impossible d'identifier les factures détaillées pour les expéditions: {', '.join(map(str, missing))}.")

        source_payments = [dict(row) for row in self.db.q(
            """
            SELECT id, ROUND(IFNULL(amount,0),2) AS amount, IFNULL(date,'') AS date, IFNULL(created_at,'') AS created_at
              FROM payments
             WHERE invoice_id=? AND IFNULL(active,1)=1 AND IFNULL(payment_kind,'INVOICE')='INVOICE'
             ORDER BY IFNULL(date,'') ASC, id ASC
            """,
            (source_invoice_id,),
        )]
        if not source_payments:
            raise ValueError('Aucun paiement direct à corriger pour cette facture.')

        target_invoices = [chosen_by_shipment[sid] for sid in shipment_ids]
        source_payment_ids = [int(row['id']) for row in source_payments]
        effective_due_total = 0.0
        for target in target_invoices:
            invoice_id = int(target['id'])
            paid_from_source = float(self.db.val(
                f"""
                SELECT ROUND(IFNULL(SUM(amount),0),2)
                  FROM client_payment_allocations
                 WHERE invoice_id=?
                   AND IFNULL(active,1)=1
                   AND payment_id IN ({','.join('?' for _ in source_payment_ids)})
                """,
                (invoice_id, *source_payment_ids),
            ) or 0.0)
            effective_due_total += float(self.db.get_invoice_due(invoice_id)) + paid_from_source

        source_total = sum(float(row['amount'] or 0.0) for row in source_payments)
        if source_total - effective_due_total > EPS_PAYMENT:
            raise ValueError("Le total des acomptes dépasse déjà le reste disponible sur les factures détaillées.")

        return {
            'source_invoice_id': source_invoice_id,
            'source_invoice_no': safe_str(payment['invoice_no']).strip(),
            'shipment_ids': shipment_ids,
            'target_invoices': target_invoices,
            'source_payments': source_payments,
            'source_total': float(source_total),
        }

    def preview_grouped_invoice_payment_repair(self, payment_id: int) -> dict[str, Any]:
        ctx = self._grouped_invoice_payment_repair_context(payment_id)
        return {
            'source_invoice_no': ctx['source_invoice_no'],
            'payment_count': len(ctx['source_payments']),
            'source_total': float(ctx['source_total']),
            'targets': [
                {
                    'invoice_id': int(item['id']),
                    'invoice_no': safe_str(item['invoice_no']).strip(),
                    'total_ttc': float(item['total_ttc'] or 0.0),
                }
                for item in ctx['target_invoices']
            ],
        }

    def repair_grouped_invoice_payment(self, payment_id: int) -> dict[str, Any]:
        ctx = self._grouped_invoice_payment_repair_context(payment_id)
        target_ids = [int(item['id']) for item in ctx['target_invoices']]
        with self.db.transaction():
            for payment_row in ctx['source_payments']:
                pid = int(payment_row['id'])
                self.db.exec("DELETE FROM client_payment_allocations WHERE payment_id=?", (pid,))
                self._apply_invoice_allocations_to_payment(
                    pid,
                    float(payment_row['amount'] or 0.0),
                    target_ids,
                    created_at=safe_str(payment_row.get('created_at')).strip() or now_iso(),
                )
            for invoice_id in target_ids:
                self._sync_invoice_payment_status(int(invoice_id))
        return {
            'source_invoice_no': ctx['source_invoice_no'],
            'payment_count': len(ctx['source_payments']),
            'source_total': float(ctx['source_total']),
            'targets': [safe_str(item['invoice_no']).strip() for item in ctx['target_invoices']],
        }

    # ------------------------------------------------------------------
    # Options
    # ------------------------------------------------------------------
    def company_options(self) -> list[str]:
        return ['Toutes'] + list(self.active_company_map().keys())

    def company_names(self) -> list[str]:
        return list(self.active_company_map().keys())

    def client_options(self) -> list[str]:
        return ['Tous'] + list(self.active_clients_map(False).keys())

    def client_names(self) -> list[str]:
        return list(self.active_clients_map(False).keys())

    def partner_names(self) -> list[str]:
        return list(self.active_clients_map(True).keys())

    def supplier_names(self) -> list[str]:
        return list(self.active_supplier_map(False).keys())

    def transporter_names(self) -> list[str]:
        names = list(self.active_transporter_map().keys())
        if names:
            return names
        return list(self.active_supplier_map(True).keys())

    def trailer_numbers(self) -> list[str]:
        rows = self.db.q(
            """SELECT DISTINCT TRIM(IFNULL(trailer_no,'')) AS trailer_no
                   FROM shipments
                   WHERE IFNULL(active,1)=1 AND TRIM(IFNULL(trailer_no,''))<>''
                   ORDER BY trailer_no"""
        )
        return _sorted_unique_strings([safe_str(r['trailer_no']) for r in rows if safe_str(r['trailer_no'])])

    def available_customs_trailers(
        self,
        company_name: str | None = None,
        client_name: str | None = None,
        current_trailer_no: str | None = None,
    ) -> list[str]:
        params: list[Any] = []
        where = ["IFNULL(s.active,1)=1", "TRIM(IFNULL(s.trailer_no,''))<>''"]

        company_name = safe_str(company_name).strip()
        if company_name:
            where.append("IFNULL(co.name,'')=?")
            params.append(company_name)

        client_name = safe_str(client_name).strip()
        if client_name:
            where.append("(IFNULL(cli.name,'')=? OR IFNULL(par.name,'')=?)")
            params.extend([client_name, client_name])

        sql = (
            "SELECT DISTINCT TRIM(IFNULL(s.trailer_no,'')) AS trailer_no "
            "FROM shipments s "
            "LEFT JOIN companies co ON co.id=s.company_id "
            "LEFT JOIN clients cli ON cli.id=s.client_id "
            "LEFT JOIN clients par ON par.id=s.partner_id "
            "WHERE " + " AND ".join(where) + " "
            "ORDER BY TRIM(IFNULL(s.trailer_no,'')) ASC"
        )
        rows = [safe_str(r['trailer_no']).strip() for r in self.db.q(sql, tuple(params)) if safe_str(r['trailer_no']).strip()]
        out = sorted(set(rows), key=_natural_sort_key)
        current = safe_str(current_trailer_no).strip()
        if current and current not in out:
            out.append(current)
            out.sort(key=_natural_sort_key)
        return out

    def shipment_final_client_records(self, shipment_id: int | None) -> list[dict[str, Any]]:
        sid = self._to_int(shipment_id)
        if not sid:
            return []
        rows = self.db.q(
            """
            SELECT c.id, IFNULL(c.name,'') AS name
              FROM shipment_final_clients sfc
              LEFT JOIN clients c ON c.id=sfc.client_id
             WHERE sfc.shipment_id=? AND IFNULL(sfc.active,1)=1
             ORDER BY IFNULL(c.name,'') ASC, sfc.id ASC
            """,
            (int(sid),),
        )
        out: list[dict[str, Any]] = []
        seen: set[int] = set()
        for row in rows:
            client_id = self._to_int(row['id'])
            name = safe_str(row['name']).strip()
            if not client_id or not name or int(client_id) in seen:
                continue
            seen.add(int(client_id))
            out.append({'id': int(client_id), 'name': name})
        return out

    def shipment_split_remaining(self, shipment_id: int | None, *, exclude_liquidation_id: int | None = None) -> dict[str, Any]:
        sid = self._to_int(shipment_id)
        empty = {
            'multi_final_clients_enabled': False,
            'total_boxes': 0.0,
            'used_boxes': 0.0,
            'remaining_boxes': 0.0,
            'total_net_weight': 0.0,
            'used_net_weight': 0.0,
            'remaining_net_weight': 0.0,
            'total_gross_weight': 0.0,
            'used_gross_weight': 0.0,
            'remaining_gross_weight': 0.0,
            'has_remaining': False,
            'allowed_final_client_ids': [],
            'allowed_final_client_names': [],
        }
        if not sid:
            return dict(empty)
        ship = self.db.one(
            """
            SELECT IFNULL(box_count,0) AS box_count,
                   IFNULL(arrival_weight,0) AS arrival_weight,
                   IFNULL(gross_weight,0) AS gross_weight,
                   IFNULL(multi_final_clients_enabled,0) AS multi_final_clients_enabled
              FROM shipments
             WHERE id=?
            """,
            (int(sid),),
        )
        if not ship:
            return dict(empty)
        sql = """
            SELECT IFNULL(SUM(CASE WHEN UPPER(IFNULL(l.line_type,'SALE'))='DEDUCTION' THEN 0 ELSE IFNULL(l.boxes,0) END),0) AS used_boxes,
                   IFNULL(SUM(CASE WHEN UPPER(IFNULL(l.line_type,'SALE'))='DEDUCTION' THEN 0 ELSE IFNULL(l.net_weight,0) END),0) AS used_net_weight,
                   IFNULL(SUM(CASE WHEN UPPER(IFNULL(l.line_type,'SALE'))='DEDUCTION' THEN 0 ELSE IFNULL(l.gross_weight,0) END),0) AS used_gross_weight
              FROM partner_liquidation_sale_lines l
              JOIN partner_liquidations pl ON pl.id=l.liquidation_id
             WHERE pl.shipment_id=? AND IFNULL(pl.active,1)=1 AND IFNULL(l.active,1)=1
        """
        params = [int(sid)]
        if exclude_liquidation_id:
            sql += " AND pl.id<>?"
            params.append(int(exclude_liquidation_id))
        used = self.db.one(sql, tuple(params))
        total_boxes = float(ship['box_count'] or 0.0)
        total_net_weight = float(ship['arrival_weight'] or 0.0)
        total_gross_weight = float(ship['gross_weight'] or 0.0)
        used_boxes = float((used['used_boxes'] if used else 0) or 0.0)
        used_net_weight = float((used['used_net_weight'] if used else 0) or 0.0)
        used_gross_weight = float((used['used_gross_weight'] if used else 0) or 0.0)
        remaining_boxes = max(total_boxes - used_boxes, 0.0)
        remaining_net_weight = max(total_net_weight - used_net_weight, 0.0)
        remaining_gross_weight = max(total_gross_weight - used_gross_weight, 0.0)
        multi_final_clients_enabled = bool(int(ship['multi_final_clients_enabled'] or 0))
        checks: list[bool] = []
        if multi_final_clients_enabled:
            if total_boxes > EPS_PAYMENT:
                checks.append(remaining_boxes > EPS_PAYMENT)
            elif total_net_weight > EPS_PAYMENT:
                checks.append(remaining_net_weight > EPS_PAYMENT)
        else:
            if total_boxes > EPS_PAYMENT:
                checks.append(remaining_boxes > EPS_PAYMENT)
            if total_net_weight > EPS_PAYMENT:
                checks.append(remaining_net_weight > EPS_PAYMENT)
        final_clients = self.shipment_final_client_records(int(sid))
        return {
            'multi_final_clients_enabled': multi_final_clients_enabled,
            'total_boxes': total_boxes,
            'used_boxes': used_boxes,
            'remaining_boxes': remaining_boxes,
            'total_net_weight': total_net_weight,
            'used_net_weight': used_net_weight,
            'remaining_net_weight': remaining_net_weight,
            'total_gross_weight': total_gross_weight,
            'used_gross_weight': used_gross_weight,
            'remaining_gross_weight': remaining_gross_weight,
            'has_remaining': (any(checks) if checks else True),
            'allowed_final_client_ids': [int(item['id']) for item in final_clients],
            'allowed_final_client_names': [safe_str(item['name']).strip() for item in final_clients],
        }

    def available_liquidation_trailers(
        self,
        record_id: int | None = None,
        company_name: str | None = None,
        client_name: str | None = None,
        partner_name: str | None = None,
        sale_mode: str | None = None,
    ) -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(s.active,1)=1", "TRIM(IFNULL(s.trailer_no,''))<>''"]
        normalized_sale_mode = safe_str(sale_mode).strip().lower()
        is_direct_sale = normalized_sale_mode.startswith('dir')
        is_consignation_sale = normalized_sale_mode.startswith('con') or not normalized_sale_mode
        if is_direct_sale:
            where.append(
                "("
                "LOWER(IFNULL(s.sale_mode,'')) LIKE 'dir%' "
                "OR ("
                "LOWER(IFNULL(s.sale_mode,'')) NOT LIKE 'con%' "
                "AND IFNULL(s.partner_id,0)=0 "
                "AND LOWER(IFNULL(ss.label,'')) NOT LIKE '%parten%'"
                ")"
                ")"
            )
        else:
            # A shipment whose sale mode is still undefined can become a
            # consignation: a missing partner must not hide its remorque.
            where.append(
                "("
                "LOWER(IFNULL(s.sale_mode,'')) NOT LIKE 'dir%' "
                "OR IFNULL(s.partner_id,0)<>0 "
                "OR LOWER(IFNULL(ss.label,'')) LIKE '%parten%'"
                ")"
            )
        company_name = safe_str(company_name).strip()
        if company_name:
            where.append("IFNULL(co.name,'')=?")
            params.append(company_name)
        client_name = safe_str(client_name).strip()
        partner_name = safe_str(partner_name).strip()
        if is_direct_sale and client_name:
            where.append("(IFNULL(cli.name,'')=? OR IFNULL(par.name,'')=?)")
            params.extend([client_name, client_name])
        sql = (
            "SELECT s.id, TRIM(IFNULL(s.trailer_no,'')) AS trailer_no, "
            "IFNULL(s.export_no,'') AS export_no, IFNULL(s.date,'') AS date, "
            "IFNULL(s.multi_final_clients_enabled,0) AS multi_final_clients_enabled, "
            "IFNULL(co.name,'') AS company_name, "
            "IFNULL(cli.name,'') AS client_name, IFNULL(par.name,'') AS partner_name, "
            "IFNULL(ss.label,'') AS status_label "
            "FROM shipments s "
            "LEFT JOIN companies co ON co.id=s.company_id "
            "LEFT JOIN clients cli ON cli.id=s.client_id "
            "LEFT JOIN clients par ON par.id=s.partner_id "
            "LEFT JOIN shipment_statuses ss ON ss.id=s.status_id "
            "WHERE " + " AND ".join(where) + " "
            "ORDER BY TRIM(IFNULL(s.trailer_no,'')) ASC, IFNULL(s.date,'') DESC, s.id DESC"
        )
        rows = [dict(r) for r in self.db.q(sql, tuple(params))]
        current_liquidation_id = self._to_int(record_id)
        current_shipment_id = None
        if current_liquidation_id:
            current_row = self.db.one(
                """
                SELECT s.id, TRIM(IFNULL(s.trailer_no,'')) AS trailer_no,
                       IFNULL(s.export_no,'') AS export_no, IFNULL(s.date,'') AS date,
                       IFNULL(s.multi_final_clients_enabled,0) AS multi_final_clients_enabled,
                       IFNULL(co.name,'') AS company_name,
                       IFNULL(cli.name,'') AS client_name, IFNULL(par.name,'') AS partner_name,
                       IFNULL(ss.label,'') AS status_label
                  FROM partner_liquidations pl
                  JOIN shipments s ON s.id=pl.shipment_id
                  LEFT JOIN companies co ON co.id=s.company_id
                  LEFT JOIN clients cli ON cli.id=s.client_id
                  LEFT JOIN clients par ON par.id=s.partner_id
                  LEFT JOIN shipment_statuses ss ON ss.id=s.status_id
                 WHERE pl.id=? AND IFNULL(pl.active,1)=1 AND IFNULL(s.active,1)=1
                """,
                (int(current_liquidation_id),),
            )
            if current_row:
                current_shipment_id = int(current_row['id'])
                found_current = False
                for row in rows:
                    if int(row.get('id') or 0) == current_shipment_id:
                        row['_force_include_current'] = True
                        found_current = True
                        break
                if not found_current:
                    # Editing an existing liquidation must always keep its shipment
                    # selectable, even if the current partner/client filters would
                    # hide it. Otherwise the form loses the remorque and recomputes
                    # customs as zero, moving the difference to rapprochement.
                    forced_row = dict(current_row)
                    forced_row['_force_include_current'] = True
                    rows.append(forced_row)
        trailer_counts: dict[str, int] = {}
        for r in rows:
            trailer = safe_str(r.get('trailer_no')).strip()
            if trailer:
                trailer_counts[trailer] = trailer_counts.get(trailer, 0) + 1
        out: list[dict[str, Any]] = []
        for r in rows:
            force_include_current = bool(r.get('_force_include_current'))
            shipment_id = int(r['id'])
            trailer = safe_str(r.get('trailer_no')).strip()
            if not trailer and force_include_current:
                trailer = safe_str(r.get('export_no')).strip() or f"#{shipment_id}"
            if not trailer:
                continue
            split_info = self.shipment_split_remaining(shipment_id, exclude_liquidation_id=current_liquidation_id)
            if current_liquidation_id:
                existing = self.db.one(
                    "SELECT id FROM partner_liquidations WHERE shipment_id=? AND IFNULL(active,1)=1 AND id<>? LIMIT 1",
                    (shipment_id, int(current_liquidation_id)),
                )
            else:
                existing = self.db.one(
                    "SELECT id FROM partner_liquidations WHERE shipment_id=? AND IFNULL(active,1)=1 LIMIT 1",
                    (shipment_id,),
                )
            has_other_active = bool(existing)
            if not force_include_current:
                if is_direct_sale:
                    if has_other_active:
                        continue
                else:
                    if split_info['multi_final_clients_enabled']:
                        if not split_info['has_remaining']:
                            continue
                    elif has_other_active:
                        continue
            company = safe_str(r.get('company_name')).strip()
            row_client_name = safe_str(r.get('client_name')).strip()
            row_partner_name = safe_str(r.get('partner_name')).strip()
            allowed_final_client_names = [
                safe_str(name).strip()
                for name in (split_info.get('allowed_final_client_names') or [])
                if safe_str(name).strip()
            ]
            if not force_include_current:
                if is_direct_sale and client_name:
                    if client_name not in {row_client_name, row_partner_name}:
                        continue
                elif is_consignation_sale:
                    # In liquidation entry, the selected partner is the billing
                    # counterparty. The remorque itself is primarily found by
                    # company + final client. Older/imported consignation
                    # shipments may have a missing or slightly different
                    # partner on the shipment row, so do not hide a remorque
                    # whose final client already matches the selected client.
                    client_matches = bool(
                        client_name and client_name in ({row_client_name} | set(allowed_final_client_names))
                    )
                    if partner_name and row_partner_name and row_partner_name != partner_name and not client_matches:
                        continue
                    if client_name and not client_matches:
                        continue
            owner_name = row_client_name or row_partner_name
            label = trailer
            if trailer_counts.get(trailer, 0) > 1:
                extras = [x for x in [safe_str(r.get('date')).strip(), company, owner_name, safe_str(r.get('export_no')).strip()] if x]
                if extras:
                    label = f"{trailer} — {' | '.join(extras)}"
            out.append({
                'shipment_id': shipment_id,
                'trailer_no': trailer,
                'label': label,
                'export_no': safe_str(r.get('export_no')),
                'date': safe_str(r.get('date')),
                'company_name': company,
                'client_name': row_client_name,
                'partner_name': row_partner_name,
                'owner_name': owner_name,
                'multi_final_clients_enabled': bool(split_info['multi_final_clients_enabled']),
                'allowed_final_client_names': allowed_final_client_names,
                'remaining_boxes': float(split_info['remaining_boxes'] or 0.0),
                'remaining_net_weight': float(split_info['remaining_net_weight'] or 0.0),
                'remaining_gross_weight': float(split_info['remaining_gross_weight'] or 0.0),
            })
        out.sort(key=lambda item: (_natural_sort_key(item.get('trailer_no') or ''), _natural_sort_key(item.get('company_name') or ''), safe_str(item.get('date') or '')))
        return out

    def currency_codes(self) -> list[str]:
        return list(self.active_currency_map().keys())

    def brand_labels(self) -> list[str]:
        return list(self.active_brand_map().keys())

    def city_names(self) -> list[str]:
        rows = self.db.q("SELECT name FROM cities WHERE IFNULL(active,1)=1 AND TRIM(IFNULL(name,''))<>'' ORDER BY name")
        return _sorted_unique_strings([safe_str(r[0]) for r in rows])

    def unit_codes(self) -> list[str]:
        rows = self.db.q("SELECT code FROM units WHERE IFNULL(active,1)=1 AND TRIM(IFNULL(code,''))<>'' ORDER BY code")
        out = _sorted_unique_strings([safe_str(r[0]) for r in rows], keep_first=['Emballage'])
        return out

    def merchandise_type_labels(self) -> list[str]:
        try:
            rows = self.db.ref_labels('MERCHANDISE_TYPE')
        except Exception:
            rows = []
        out = _sorted_unique_strings([safe_str(x) for x in rows if safe_str(x).strip()])
        if not out:
            out = ['Pastèque delta', 'Melon']
        return _sorted_unique_strings(out)

    def shipment_status_options(self) -> list[str]:
        rows = self.db.q("SELECT label FROM shipment_statuses WHERE IFNULL(active,1)=1 ORDER BY label")
        return ['Tous'] + _sorted_unique_strings([safe_str(r[0]) for r in rows])

    def shipment_status_labels(self) -> list[str]:
        return [x for x in self.shipment_status_options() if x != 'Tous']

    def invoice_status_options(self) -> list[str]:
        rows = self.db.q("SELECT label FROM invoice_statuses WHERE IFNULL(active,1)=1 ORDER BY label")
        return ['Tous'] + _sorted_unique_strings([safe_str(r[0]) for r in rows])

    def invoice_status_labels(self) -> list[str]:
        return [x for x in self.invoice_status_options() if x != 'Tous']

    def payment_method_options(self) -> list[str]:
        rows = self.db.q("SELECT label FROM payment_methods WHERE IFNULL(active,1)=1 ORDER BY label")
        return ['Toutes'] + _sorted_unique_strings([safe_str(r[0]) for r in rows])

    def payment_method_labels(self) -> list[str]:
        return [x for x in self.payment_method_options() if x != 'Toutes']

    def expense_category_labels(self) -> list[str]:
        rows = self.db.q("SELECT label FROM expense_categories WHERE IFNULL(active,1)=1 ORDER BY label")
        return _sorted_unique_strings([safe_str(r[0]) for r in rows])

    def dossier_references(self) -> list[str]:
        rows = self.db.q("SELECT reference FROM dossiers WHERE IFNULL(active,1)=1 ORDER BY id DESC")
        return _sorted_unique_strings([safe_str(r[0]) for r in rows if safe_str(r[0]).strip()])

    # ------------------------------------------------------------------
    # Dashboard / listings
    # ------------------------------------------------------------------
    def dashboard_metrics(self) -> dict[str, Any]:
        shipments = self.db.val("SELECT COUNT(*) FROM shipments WHERE IFNULL(active,1)=1") or 0
        invoices = self.db.val("SELECT COUNT(*) FROM invoices WHERE IFNULL(active,1)=1") or 0
        clients = self.db.val("SELECT COUNT(*) FROM clients WHERE IFNULL(active,1)=1") or 0
        suppliers = self.db.val("SELECT COUNT(*) FROM suppliers WHERE IFNULL(active,1)=1") or 0
        inv_total = self.db.val("SELECT ROUND(COALESCE(SUM(IFNULL(total_ttc,0)),0),2) FROM invoices WHERE IFNULL(active,1)=1") or 0
        pay_total = self.db.val("SELECT ROUND(COALESCE(SUM(IFNULL(amount,0)),0),2) FROM payments WHERE IFNULL(active,1)=1") or 0
        expenses_total = self.db.val("SELECT ROUND(COALESCE(SUM(IFNULL(amount,0)),0),2) FROM expenses WHERE IFNULL(active,1)=1") or 0
        open_supplier_invoices = self.db.val("SELECT COUNT(*) FROM supplier_invoices WHERE IFNULL(active,1)=1") or 0
        customs_count = self.db.val("SELECT COUNT(*) FROM customs_clearances WHERE IFNULL(active,1)=1") or 0
        return {
            'shipments': int(shipments or 0),
            'invoices': int(invoices or 0),
            'clients': int(clients or 0),
            'suppliers': int(suppliers or 0),
            'invoice_total': _f(inv_total),
            'payment_total': _f(pay_total),
            'expenses_total': _f(expenses_total),
            'supplier_invoices': int(open_supplier_invoices or 0),
            'customs_count': int(customs_count or 0),
        }

    def recent_shipments(self, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.db.q(
            """
            SELECT s.id,
                   IFNULL(s.export_no,'') AS export_no,
                   IFNULL(s.date,'') AS date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(cl.name,'') AS client,
                   IFNULL(s.trailer_no,'') AS trailer,
                   IFNULL(ss.label,'') AS status,
                   IFNULL(s.gross_weight,0) AS gross_weight
            FROM shipments s
            LEFT JOIN companies co ON co.id=s.company_id
            LEFT JOIN clients cl ON cl.id=COALESCE(s.partner_id, s.client_id)
            LEFT JOIN shipment_statuses ss ON ss.id=s.status_id
            WHERE IFNULL(s.active,1)=1
            ORDER BY IFNULL(s.date,'' ) DESC, s.id DESC
            LIMIT ?
            """,
            (int(limit),),
        )
        return [dict(r) for r in rows]

    def recent_invoices(self, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.db.q(
            """
            SELECT i.id,
                   IFNULL(i.invoice_no,'') AS invoice_no,
                   IFNULL(i.date,'') AS date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(cl.name,'') AS client,
                   IFNULL(cu.code,'') AS currency,
                   IFNULL(st.label,'') AS status,
                   ROUND(IFNULL(i.total_ttc,0),2) AS total_ttc
            FROM invoices i
            LEFT JOIN companies co ON co.id=i.company_id
            LEFT JOIN clients cl ON cl.id=i.client_id
            LEFT JOIN currencies cu ON cu.id=i.currency_id
            LEFT JOIN invoice_statuses st ON st.id=i.status_id
            WHERE IFNULL(i.active,1)=1
            ORDER BY IFNULL(i.date,'' ) DESC, i.id DESC
            LIMIT ?
            """,
            (int(limit),),
        )
        return [dict(r) for r in rows]

    def shipment_records(self, search: str = '', company: str = 'Toutes', client: str = 'Tous', status: str = 'Tous') -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(s.active,1)=1"]
        if company and not _is_all_token(company):
            where.append('co.name=?')
            params.append(company)
        if client and not _is_all_token(client):
            where.append('cl.name=?')
            params.append(client)
        if status and not _is_all_token(status):
            where.append('ss.label=?')
            params.append(status)
        if search:
            like = f"%{search.strip()}%"
            where.append("(IFNULL(s.export_no,'') LIKE ? OR IFNULL(s.trailer_no,'') LIKE ? OR IFNULL(s.truck_no,'') LIKE ? OR IFNULL(cl.name,'') LIKE ? OR IFNULL(co.name,'') LIKE ? OR IFNULL(s.partner_ref,'') LIKE ?)")
            params.extend([like, like, like, like, like, like])
        rows = self.db.q(
            f"""
            WITH liq_map AS (
                SELECT shipment_id, COUNT(1) AS liquidation_count
                  FROM partner_liquidations
                 WHERE IFNULL(active,1)=1
                   AND shipment_id IS NOT NULL
                 GROUP BY shipment_id
            ),
            customs_rows AS (
                SELECT s.id AS shipment_id, COUNT(cc.id) AS customs_record_count
                  FROM shipments s
                  JOIN customs_clearances cc
                    ON (
                        cc.shipment_id=s.id
                        OR (
                            cc.shipment_id IS NULL
                            AND TRIM(IFNULL(cc.trailer_no,'')) = TRIM(IFNULL(s.trailer_no,''))
                            AND IFNULL(cc.company_id,0)=IFNULL(s.company_id,0)
                        )
                   )
                   AND IFNULL(cc.active,1)=1
                 WHERE IFNULL(s.active,1)=1
                 GROUP BY s.id
            ),
            shipment_invoices AS (
                SELECT s.id AS shipment_id, i.id AS invoice_id
                  FROM shipments s
                  JOIN invoices i ON i.shipment_id=s.id
                 WHERE IFNULL(s.active,1)=1
                   AND IFNULL(i.active,1)=1
                UNION
                SELECT isl.shipment_id, isl.invoice_id
                  FROM invoice_shipment_links isl
                  JOIN invoices i ON i.id=isl.invoice_id AND IFNULL(i.active,1)=1
                 WHERE IFNULL(isl.active,1)=1
            ),
            payment_links AS (
                SELECT DISTINCT si.shipment_id, p.id AS payment_id
                  FROM shipment_invoices si
                  JOIN payments p ON p.invoice_id=si.invoice_id
                 WHERE IFNULL(p.active,1)=1
                UNION
                SELECT DISTINCT si.shipment_id, a.payment_id
                  FROM shipment_invoices si
                  JOIN client_payment_allocations a ON a.invoice_id=si.invoice_id
                  JOIN payments p ON p.id=a.payment_id
                 WHERE IFNULL(a.active,1)=1
                   AND IFNULL(p.active,1)=1
                UNION
                SELECT DISTINCT a.shipment_id, a.payment_id
                  FROM client_payment_allocations a
                  JOIN payments p ON p.id=a.payment_id
                 WHERE a.shipment_id IS NOT NULL
                   AND IFNULL(a.active,1)=1
                   AND IFNULL(p.active,1)=1
            ),
            payment_rows AS (
                SELECT pl.shipment_id, COUNT(DISTINCT pl.payment_id) AS payment_record_count
                  FROM payment_links pl
                 GROUP BY shipment_id
            ),
            payment_att AS (
                SELECT pl.shipment_id, COUNT(a.id) AS payment_attachment_count
                  FROM payment_links pl
                  JOIN attachments a
                    ON a.entity_type='payment'
                   AND a.entity_id=pl.payment_id
                   AND IFNULL(a.active,1)=1
                 GROUP BY shipment_id
            ),
            invoice_map AS (
                SELECT shipment_id, COUNT(DISTINCT invoice_id) AS invoice_count
                  FROM shipment_invoices
                 GROUP BY shipment_id
            ),
            shipment_att AS (
                SELECT entity_id AS shipment_id, COUNT(id) AS shipment_attachment_count
                  FROM attachments
                 WHERE entity_type='shipment'
                   AND IFNULL(active,1)=1
                 GROUP BY entity_id
            )
            SELECT s.id,
                   IFNULL(s.export_no,'') AS export_no,
                   IFNULL(s.partner_ref,'') AS partner_ref,
                   IFNULL(s.date,'') AS date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(cl.name,'') AS client,
                   IFNULL(s.sale_mode,'') AS sale_mode,
                   IFNULL(s.truck_no,'') AS truck_no,
                   IFNULL(s.trailer_no,'') AS trailer_no,
                   IFNULL(s.plomb,'') AS plomb,
                   IFNULL(s.commodity,'') AS commodity,
                   IFNULL(b.label,'') AS brand_label,
                   IFNULL(s.package_type,'') AS package_type,
                   IFNULL(s.box_count,0) AS box_count,
                   ROUND(IFNULL(s.gross_weight,0),2) AS gross_weight,
                   ROUND(IFNULL(s.arrival_weight,0),2) AS arrival_weight,
                   ROUND(IFNULL(s.unit_price,0),3) AS unit_price,
                   IFNULL(cur.code,'') AS currency,
                   IFNULL(ss.label,'') AS status,
                   IFNULL(s.notes,'') AS notes,
                   IFNULL(s.driver_name,'') AS driver_name,
                   IFNULL(t.name,'') AS transporter_name,
                   IFNULL(liq_map.liquidation_count,0) AS liquidation_count,
                   IFNULL(invoice_map.invoice_count,0) AS invoice_count,
                   IFNULL(customs_rows.customs_record_count,0) AS customs_record_count,
                   IFNULL(payment_att.payment_attachment_count,0) AS payment_attachment_count,
                   IFNULL(payment_rows.payment_record_count,0) AS payment_record_count,
                   IFNULL(shipment_att.shipment_attachment_count,0) AS shipment_attachment_count
            FROM shipments s
            LEFT JOIN companies co ON co.id=s.company_id
            LEFT JOIN clients cl ON cl.id=COALESCE(s.partner_id, s.client_id)
            LEFT JOIN shipment_statuses ss ON ss.id=s.status_id
            LEFT JOIN currencies cur ON cur.id=s.currency_id
            LEFT JOIN transporters t ON t.id=s.transporter_id
            LEFT JOIN brands b ON b.id=s.brand_id
            LEFT JOIN liq_map ON liq_map.shipment_id=s.id
            LEFT JOIN invoice_map ON invoice_map.shipment_id=s.id
            LEFT JOIN customs_rows ON customs_rows.shipment_id=s.id
            LEFT JOIN payment_att ON payment_att.shipment_id=s.id
            LEFT JOIN payment_rows ON payment_rows.shipment_id=s.id
            LEFT JOIN shipment_att ON shipment_att.shipment_id=s.id
            WHERE {' AND '.join(where)}
            ORDER BY IFNULL(s.date,'' ) ASC, s.id ASC
            """,
            tuple(params),
        )
        return [dict(r) for r in rows]

    def shipment_situation_rows(self, shipment_ids: list[int]) -> list[dict[str, Any]]:
        ordered_ids: list[int] = []
        seen: set[int] = set()
        for raw in shipment_ids or []:
            try:
                sid = int(raw or 0)
            except Exception:
                continue
            if sid <= 0 or sid in seen:
                continue
            seen.add(sid)
            ordered_ids.append(sid)
        if not ordered_ids:
            return []

        selected_values = ', '.join('(?, ?)' for _ in ordered_ids)
        params: list[Any] = []
        for sort_order, sid in enumerate(ordered_ids):
            params.extend([sid, sort_order])

        rows = self.db.q(
            f"""
            WITH selected(shipment_id, sort_order) AS (
                VALUES {selected_values}
            ),
            liquidation_totals AS (
                SELECT pl.shipment_id,
                       ROUND(SUM(
                           IFNULL(pl.gross_sales,0)
                           - (IFNULL(pl.gross_sales,0) * IFNULL(pl.commercial_discount_rate,0) / 100.0)
                           - IFNULL(pl.manual_fees,0)
                           + IFNULL(pl.tva_amount,0)
                       ), 2) AS liquidation_amount,
                       ROUND(SUM(
                           CASE
                               WHEN (IFNULL(pl.other_fees,0) - IFNULL(pl.manual_fees,0)) < 0 THEN 0
                               ELSE (IFNULL(pl.other_fees,0) - IFNULL(pl.manual_fees,0))
                           END
                       ), 2) AS liquidation_customs_amount,
                       ROUND(SUM(IFNULL(pl.commission_amount,0)), 2) AS commission_amount,
                       ROUND(SUM(IFNULL(pl.net_amount,0)), 2) AS net_amount,
                       MAX(IFNULL(cu.code,'')) AS currency
                  FROM partner_liquidations pl
                  JOIN selected sel ON sel.shipment_id=pl.shipment_id
                  LEFT JOIN currencies cu ON cu.id=pl.currency_id
                 WHERE IFNULL(pl.active,1)=1
                   AND pl.shipment_id IS NOT NULL
                 GROUP BY pl.shipment_id
            ),
            customs_totals AS (
                SELECT s.id AS shipment_id,
                       ROUND(SUM(IFNULL(cc.amount,0)), 2) AS customs_amount
                  FROM shipments s
                  JOIN selected sel ON sel.shipment_id=s.id
                  JOIN customs_clearances cc
                    ON (
                        cc.shipment_id=s.id
                        OR (
                            cc.shipment_id IS NULL
                            AND IFNULL(cc.company_id,0)=IFNULL(s.company_id,0)
                            AND REPLACE(REPLACE(REPLACE(UPPER(TRIM(IFNULL(cc.trailer_no,''))), ' ', ''), '-', ''), '/', '')
                                = REPLACE(REPLACE(REPLACE(UPPER(TRIM(IFNULL(s.trailer_no,''))), ' ', ''), '-', ''), '/', '')
                        )
                   )
                   AND IFNULL(cc.active,1)=1
                 WHERE IFNULL(s.active,1)=1
                 GROUP BY s.id
            ),
            invoice_candidates AS (
                SELECT sel.shipment_id,
                       i.id AS invoice_id,
                       IFNULL(i.invoice_no,'') AS invoice_no,
                       IFNULL(ist.label,'') AS invoice_status
                  FROM selected sel
                  JOIN invoices i ON i.shipment_id=sel.shipment_id
                  LEFT JOIN invoice_statuses ist ON ist.id=i.status_id
                 WHERE IFNULL(i.active,1)=1
                UNION
                SELECT sel.shipment_id,
                       i.id AS invoice_id,
                       IFNULL(i.invoice_no,'') AS invoice_no,
                       IFNULL(ist.label,'') AS invoice_status
                  FROM selected sel
                  JOIN invoice_shipment_links isl
                    ON isl.shipment_id=sel.shipment_id
                   AND IFNULL(isl.active,1)=1
                  JOIN invoices i ON i.id=isl.invoice_id
                  LEFT JOIN invoice_statuses ist ON ist.id=i.status_id
                 WHERE IFNULL(i.active,1)=1
                UNION
                SELECT pl.shipment_id,
                       i.id AS invoice_id,
                       IFNULL(i.invoice_no,'') AS invoice_no,
                       IFNULL(ist.label,'') AS invoice_status
                  FROM selected sel
                  JOIN partner_liquidations pl
                    ON pl.shipment_id=sel.shipment_id
                   AND IFNULL(pl.active,1)=1
                   AND pl.invoice_id IS NOT NULL
                  JOIN invoices i ON i.id=pl.invoice_id
                  LEFT JOIN invoice_statuses ist ON ist.id=i.status_id
                 WHERE IFNULL(i.active,1)=1
                UNION
                SELECT vic.shipment_id,
                       i.id AS invoice_id,
                       IFNULL(i.invoice_no,'') AS invoice_no,
                       IFNULL(ist.label,'') AS invoice_status
                  FROM selected sel
                  JOIN v_liquidation_invoice_coverage vic ON vic.shipment_id=sel.shipment_id
                  JOIN invoices i ON i.id=vic.invoice_id
                  LEFT JOIN invoice_statuses ist ON ist.id=i.status_id
                 WHERE IFNULL(i.active,1)=1
                UNION
                SELECT ia.shipment_id,
                       i.id AS invoice_id,
                       IFNULL(i.invoice_no,'') AS invoice_no,
                       IFNULL(ist.label,'') AS invoice_status
                  FROM selected sel
                  JOIN invoice_advance_allocations ia
                    ON ia.shipment_id=sel.shipment_id
                   AND IFNULL(ia.active,1)=1
                   AND ia.advance_invoice_id IS NOT NULL
                  JOIN invoices i ON i.id=ia.advance_invoice_id
                  LEFT JOIN invoice_statuses ist ON ist.id=i.status_id
                 WHERE IFNULL(i.active,1)=1
            ),
            invoice_distinct AS (
                SELECT DISTINCT shipment_id, invoice_id, invoice_no, invoice_status
                  FROM invoice_candidates
                 WHERE invoice_id IS NOT NULL
            ),
            invoice_agg AS (
                SELECT shipment_id,
                       REPLACE(GROUP_CONCAT(DISTINCT NULLIF(TRIM(invoice_no),'')), ',', ' | ') AS invoice_numbers,
                       REPLACE(GROUP_CONCAT(DISTINCT NULLIF(TRIM(invoice_status),'')), ',', ' | ') AS invoice_statuses
                  FROM invoice_distinct
                 GROUP BY shipment_id
            )
            SELECT s.id,
                   IFNULL(s.date,'') AS shipment_date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(cl.name,'') AS client,
                   IFNULL(s.trailer_no,'') AS trailer_no,
                   IFNULL(b.label,'') AS brand,
                   IFNULL(s.arrival_weight,0) AS net_weight,
                   lt.shipment_id IS NOT NULL AS has_liquidation,
                   ct.shipment_id IS NOT NULL AS has_customs,
                   ROUND(IFNULL(lt.liquidation_amount,0),2) AS liquidation_amount,
                   ROUND(
                       CASE
                           WHEN IFNULL(lt.liquidation_customs_amount,0) > 0 THEN IFNULL(lt.liquidation_customs_amount,0)
                           ELSE IFNULL(ct.customs_amount,0)
                       END,
                       2
                   ) AS customs_amount,
                   ROUND(IFNULL(lt.commission_amount,0),2) AS commission_amount,
                   ROUND(IFNULL(lt.net_amount,0),2) AS net_amount,
                   IFNULL(lt.currency,'') AS currency,
                   IFNULL(ia.invoice_numbers,'') AS invoice_no,
                   IFNULL(ia.invoice_statuses,'') AS invoice_status
              FROM selected sel
              JOIN shipments s ON s.id=sel.shipment_id
              LEFT JOIN companies co ON co.id=s.company_id
              LEFT JOIN clients cl ON cl.id=COALESCE(s.partner_id, s.client_id)
              LEFT JOIN brands b ON b.id=s.brand_id
              LEFT JOIN liquidation_totals lt ON lt.shipment_id=s.id
              LEFT JOIN customs_totals ct ON ct.shipment_id=s.id
              LEFT JOIN invoice_agg ia ON ia.shipment_id=s.id
             WHERE IFNULL(s.active,1)=1
             ORDER BY sel.sort_order ASC
            """,
            tuple(params),
        )
        paid: dict[int, list[float]] = {}
        for debt in self.debt_records():
            amounts = paid.setdefault(int(debt['shipment_id'] or 0), [0.0, 0.0])
            amounts[0] += float(debt['paid'] or 0)
            amounts[1] += float(debt['due'] or 0)
        records = []
        for row in rows:
            received, due = paid.get(int(row['id']), (0.0, 0.0))
            records.append({**dict(row), 'received': round(received, 2), 'due': round(due, 2)})
        return records

    def invoice_records(self, search: str = '', company: str = 'Toutes', client: str = 'Tous', status: str = 'Tous') -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(i.active,1)=1"]
        if company and not _is_all_token(company):
            where.append('co.name=?')
            params.append(company)
        if client and not _is_all_token(client):
            where.append('cl.name=?')
            params.append(client)
        if status and not _is_all_token(status):
            where.append('st.label=?')
            params.append(status)
        if search:
            like = f"%{search.strip()}%"
            where.append(
                "("
                "IFNULL(i.invoice_no,'') LIKE ? OR "
                "IFNULL(i.date,'') LIKE ? OR "
                "IFNULL(cl.name,'') LIKE ? OR "
                "IFNULL(co.name,'') LIKE ? OR "
                "IFNULL(linked.trailers,'') LIKE ? OR "
                "IFNULL(cu.code,'') LIKE ? OR "
                "IFNULL(st.label,'') LIKE ? OR "
                "IFNULL(i.notes,'') LIKE ?"
                ")"
            )
            params.extend([like, like, like, like, like, like, like, like])
        rows = self.db.q(
            f"""
            SELECT i.id,
                   IFNULL(i.invoice_no,'') AS invoice_no,
                   IFNULL(i.date,'') AS date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(cl.name,'') AS client,
                   TRIM(COALESCE(NULLIF(IFNULL(linked.trailers,''),''), IFNULL(s.trailer_no,''))) AS remorque,
                   IFNULL(cu.code,'') AS currency,
                   ROUND(IFNULL(i.total_ht,0),2) AS total_ht,
                   ROUND(IFNULL(i.total_ttc,0),2) AS total_ttc,
                   IFNULL(st.label,'') AS status,
                   IFNULL(i.shipment_id,'') AS shipment_id,
                   IFNULL(i.notes,'') AS notes,
                   IFNULL(i.linked_from_shipment,0) AS linked_from_shipment
            FROM invoices i
            LEFT JOIN companies co ON co.id=i.company_id
            LEFT JOIN clients cl ON cl.id=i.client_id
            LEFT JOIN shipments s ON s.id=i.shipment_id
            LEFT JOIN (
                SELECT isl.invoice_id,
                       REPLACE(GROUP_CONCAT(DISTINCT TRIM(IFNULL(s2.trailer_no,''))), ',', ' | ') AS trailers
                  FROM invoice_shipment_links isl
                  JOIN shipments s2 ON s2.id=isl.shipment_id
                 WHERE IFNULL(isl.active,1)=1
                   AND TRIM(IFNULL(s2.trailer_no,''))<>''
                 GROUP BY isl.invoice_id
            ) linked ON linked.invoice_id=i.id
            LEFT JOIN currencies cu ON cu.id=i.currency_id
            LEFT JOIN invoice_statuses st ON st.id=i.status_id
            WHERE {' AND '.join(where)}
            ORDER BY IFNULL(i.date,'' ) ASC, i.id ASC
            """,
            tuple(params),
        )
        records: list[dict[str, Any]] = []
        for row in rows:
            record = dict(row)
            record['__search_text'] = _search_blob(
                record.get('remorque'),
                record.get('status'),
                record.get('notes'),
            )
            records.append(record)
        return records

    def payment_records(
        self,
        search: str = '',
        company: str = 'Toutes',
        client: str = 'Tous',
        date_from: str = '',
        date_to: str = '',
        payer: str = '',
        shipment_client: str = '',
    ) -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(p.active,1)=1"]
        if company and not _is_all_token(company):
            where.append('co.name=?')
            params.append(company)
        payer_filter = safe_str(payer).strip() or safe_str(client).strip()
        if payer_filter and not _is_all_token(payer_filter):
            where.append('cl.name=?')
            params.append(payer_filter)
        shipment_client_filter = safe_str(shipment_client).strip()
        if shipment_client_filter and not _is_all_token(shipment_client_filter):
            where.append(
                "("
                "INSTR(' | ' || IFNULL(inv.shipment_clients,'') || ' | ', ' | ' || ? || ' | ') > 0 OR "
                "INSTR(' | ' || IFNULL(al.alloc_shipment_client_summary,'') || ' | ', ' | ' || ? || ' | ') > 0"
                ")"
            )
            params.extend([shipment_client_filter, shipment_client_filter])
        if (date_from or '').strip():
            where.append("SUBSTR(IFNULL(p.date,''),1,10) >= ?")
            params.append((date_from or '').strip()[:10])
        if (date_to or '').strip():
            where.append("SUBSTR(IFNULL(p.date,''),1,10) <= ?")
            params.append((date_to or '').strip()[:10])
        if search:
            like = f"%{search.strip()}%"
            where.append(
                "("
                "IFNULL(p.date,'') LIKE ? OR "
                "CASE "
                "WHEN IFNULL(p.payment_kind,'INVOICE')='ADVANCE' THEN 'Paiement multiple / acompte' "
                "WHEN IFNULL(p.payment_kind,'INVOICE')='UNASSIGNED' THEN 'Virement non affecté' "
                "ELSE 'Paiement facture unique' "
                "END LIKE ? OR "
                "IFNULL(co.name,'') LIKE ? OR "
                "IFNULL(cl.name,'') LIKE ? OR "
                "IFNULL(inv.shipment_clients,'') LIKE ? OR "
                "IFNULL(al.alloc_shipment_client_summary,'') LIKE ? OR "
                "IFNULL(i.invoice_no,'') LIKE ? OR "
                "IFNULL(al.alloc_invoice_nos,'') LIKE ? OR "
                "IFNULL(p.notes,'') LIKE ? OR "
                "IFNULL(p.bank_ref,'') LIKE ? OR "
                "IFNULL(inv.trailers,'') LIKE ? OR "
                "IFNULL(al.alloc_trailer_summary,'') LIKE ? OR "
                "IFNULL(inv.trucks,'') LIKE ? OR "
                "IFNULL(al.alloc_truck_summary,'') LIKE ? OR "
                "IFNULL(inv.exports,'') LIKE ? OR "
                "IFNULL(al.alloc_export_summary,'') LIKE ?"
                ")"
            )
            params.extend([like, like, like, like, like, like, like, like, like, like, like, like, like, like, like, like])
        rows = self.db.q(
            f"""
            WITH liquidation_client_source AS (
                SELECT DISTINCT pl.shipment_id,
                       NULLIF(TRIM(IFNULL(cliq.name,'')), '') AS client_name
                  FROM partner_liquidations pl
                  LEFT JOIN clients cliq ON cliq.id=pl.client_id
                 WHERE IFNULL(pl.active,1)=1
                   AND pl.shipment_id IS NOT NULL
            ),
            liquidation_clients AS (
                SELECT shipment_id,
                       GROUP_CONCAT(client_name, ' | ') AS clients
                  FROM liquidation_client_source
                 WHERE client_name IS NOT NULL
                 GROUP BY shipment_id
            ),
            invoice_ref_source AS (
                SELECT iref.id AS invoice_id,
                       NULLIF(TRIM(IFNULL(sref.trailer_no,'')), '') AS trailer_no,
                       NULLIF(TRIM(IFNULL(sref.truck_no,'')), '') AS truck_no,
                       NULLIF(TRIM(IFNULL(sref.export_no,'')), '') AS export_no,
                       COALESCE(
                           NULLIF(TRIM(IFNULL(pliref_client.name,'')), ''),
                           NULLIF(TRIM(IFNULL(liq_sref.clients,'')), ''),
                           NULLIF(TRIM(IFNULL(sref_client.name,'')), ''),
                           NULLIF(TRIM(IFNULL(iref_client.name,'')), '')
                       ) AS client_name
                  FROM invoices iref
                  LEFT JOIN shipments sref ON sref.id=iref.shipment_id
                  LEFT JOIN clients sref_client ON sref_client.id=sref.client_id
                  LEFT JOIN clients iref_client ON iref_client.id=iref.client_id
                  LEFT JOIN partner_liquidations pliref ON pliref.invoice_id=iref.id AND IFNULL(pliref.active,1)=1
                  LEFT JOIN clients pliref_client ON pliref_client.id=pliref.client_id
                  LEFT JOIN liquidation_clients liq_sref ON liq_sref.shipment_id=sref.id
                 WHERE IFNULL(iref.active,1)=1
                UNION ALL
                SELECT isl.invoice_id,
                       NULLIF(TRIM(IFNULL(slink.trailer_no,'')), '') AS trailer_no,
                       NULLIF(TRIM(IFNULL(slink.truck_no,'')), '') AS truck_no,
                       NULLIF(TRIM(IFNULL(slink.export_no,'')), '') AS export_no,
                       COALESCE(
                           NULLIF(TRIM(IFNULL(pllink_client.name,'')), ''),
                           NULLIF(TRIM(IFNULL(liq_slink.clients,'')), ''),
                           NULLIF(TRIM(IFNULL(slink_client.name,'')), '')
                       ) AS client_name
                  FROM invoice_shipment_links isl
                  JOIN shipments slink ON slink.id=isl.shipment_id
                  LEFT JOIN clients slink_client ON slink_client.id=slink.client_id
                  LEFT JOIN partner_liquidations pllink ON pllink.id=isl.liquidation_id AND IFNULL(pllink.active,1)=1
                  LEFT JOIN clients pllink_client ON pllink_client.id=pllink.client_id
                  LEFT JOIN liquidation_clients liq_slink ON liq_slink.shipment_id=slink.id
                 WHERE IFNULL(isl.active,1)=1
            ),
            invoice_refs AS (
                SELECT src.invoice_id,
                       REPLACE(GROUP_CONCAT(DISTINCT src.trailer_no), ',', ' | ') AS trailers,
                       REPLACE(GROUP_CONCAT(DISTINCT src.truck_no), ',', ' | ') AS trucks,
                       REPLACE(GROUP_CONCAT(DISTINCT src.export_no), ',', ' | ') AS exports,
                       (
                           SELECT GROUP_CONCAT(client_name, ' | ')
                             FROM (
                                   SELECT DISTINCT client_name
                                     FROM invoice_ref_source csrc
                                    WHERE csrc.invoice_id=src.invoice_id
                                      AND client_name IS NOT NULL
                                      AND TRIM(client_name)<>''
                                    ORDER BY client_name
                             )
                       ) AS shipment_clients
                  FROM invoice_ref_source src
                 GROUP BY src.invoice_id
            )
            SELECT p.id,
                   IFNULL(p.date,'') AS date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(cl.name,'') AS client,
                   IFNULL(cl.name,'') AS payer,
                   COALESCE(NULLIF(TRIM(IFNULL(inv.shipment_clients,'')),''), IFNULL(al.alloc_shipment_client_summary,'')) AS shipment_client,
                   IFNULL(i.invoice_no,'') AS invoice_no,
                   IFNULL(al.alloc_invoice_nos,'') AS alloc_invoice_nos,
                   IFNULL(pm.label,'') AS method,
                   IFNULL(cu.code,'') AS currency,
                   COALESCE(NULLIF(TRIM(IFNULL(inv.trailers,'')),''), IFNULL(al.alloc_trailer_summary,'')) AS trailer_no,
                   COALESCE(NULLIF(TRIM(IFNULL(inv.trucks,'')),''), IFNULL(al.alloc_truck_summary,'')) AS truck_no,
                   COALESCE(NULLIF(TRIM(IFNULL(inv.exports,'')),''), IFNULL(al.alloc_export_summary,'')) AS export_no,
                   ROUND(IFNULL(p.amount,0),2) AS amount,
                   ROUND(IFNULL(p.transfer_fee,0),2) AS transfer_fee,
                   ROUND(COALESCE(p.received_bank, IFNULL(p.amount,0) - IFNULL(p.transfer_fee,0)),2) AS received_bank,
                   CASE
                     WHEN IFNULL(p.payment_kind,'INVOICE')='INVOICE' THEN ROUND(IFNULL(p.amount,0),2)
                     ELSE ROUND(IFNULL(al.affecte,0),2)
                   END AS allocated_amount,
                    CASE
                      WHEN IFNULL(p.payment_kind,'INVOICE')='INVOICE' THEN 0.0
                      ELSE ROUND(MAX(IFNULL(p.amount,0) - IFNULL(al.affecte,0),0),2)
                      END AS unallocated_amount,
                      ROUND(IFNULL(lc.liquidation_covered,0),2) AS liquidation_covered_amount,
                      ROUND(MAX(IFNULL(p.amount,0) - IFNULL(lc.liquidation_covered,0),0),2) AS non_liquidation_amount,
                      IFNULL(al.alloc_summary,'') AS allocation_summary,
                     IFNULL(p.bank_ref,'') AS bank_ref,
                     IFNULL(p.notes,'') AS notes,
                     CASE
                      WHEN IFNULL(p.payment_kind,'INVOICE')='ADVANCE' THEN 'Paiement multiple / acompte'
                      WHEN IFNULL(p.payment_kind,'INVOICE')='UNASSIGNED' THEN 'Virement non affecté'
                      ELSE 'Paiement facture unique'
                     END AS payment_kind,
                     IFNULL(p.invoice_id,'') AS invoice_id
            FROM payments p
            LEFT JOIN invoices i ON i.id=p.invoice_id
            LEFT JOIN invoice_refs inv ON inv.invoice_id=i.id
            LEFT JOIN clients cl ON cl.id=COALESCE(p.client_id, i.client_id)
            LEFT JOIN companies co ON co.id=COALESCE(p.company_id, i.company_id)
            LEFT JOIN payment_methods pm ON pm.id=p.method_id
            LEFT JOIN currencies cu ON cu.id=p.currency_id
            LEFT JOIN (
                SELECT a.payment_id,
                       ROUND(SUM(IFNULL(a.amount,0)),2) AS affecte,
                       GROUP_CONCAT(
                           CASE
                             WHEN a.invoice_id IS NOT NULL THEN IFNULL(i2.invoice_no, 'Facture #' || a.invoice_id) || ' (' || printf('%.2f', IFNULL(a.amount,0)) || ')'
                             WHEN a.shipment_id IS NOT NULL THEN IFNULL(NULLIF(TRIM(IFNULL(s2.trailer_no,'')),''), 'Expédition ' || IFNULL(s2.export_no,'')) || ' (' || printf('%.2f', IFNULL(a.amount,0)) || ')'
                             ELSE NULL
                           END,
                           ' | '
                       ) AS alloc_summary,
                       GROUP_CONCAT(DISTINCT NULLIF(TRIM(IFNULL(i2.invoice_no,'')),'')) AS alloc_invoice_nos,
                       REPLACE(
                           GROUP_CONCAT(
                               DISTINCT CASE
                                   WHEN a.shipment_id IS NOT NULL THEN NULLIF(TRIM(IFNULL(s2.trailer_no,'')), '')
                                   ELSE NULLIF(TRIM(IFNULL(inv2.trailers,'')), '')
                               END
                           ),
                           ',', ' | '
                       ) AS alloc_trailer_summary,
                       REPLACE(
                           GROUP_CONCAT(
                               DISTINCT CASE
                                   WHEN a.shipment_id IS NOT NULL THEN NULLIF(TRIM(IFNULL(s2.truck_no,'')), '')
                                   ELSE NULLIF(TRIM(IFNULL(inv2.trucks,'')), '')
                               END
                           ),
                           ',', ' | '
                       ) AS alloc_truck_summary,
                       REPLACE(
                           GROUP_CONCAT(
                               DISTINCT CASE
                                   WHEN a.shipment_id IS NOT NULL THEN NULLIF(TRIM(IFNULL(s2.export_no,'')), '')
                                   ELSE NULLIF(TRIM(IFNULL(inv2.exports,'')), '')
                               END
                           ),
                           ',', ' | '
                       ) AS alloc_export_summary,
                       (
                           SELECT GROUP_CONCAT(client_name, ' | ')
                             FROM (
                                   SELECT DISTINCT client_name
                                     FROM (
                                           SELECT CASE
                                                    WHEN ac.liquidation_id IS NOT NULL THEN NULLIF(TRIM(IFNULL(pl_alloc_client_c.name,'')), '')
                                                    WHEN ac.shipment_id IS NOT NULL THEN COALESCE(
                                                        NULLIF(TRIM(IFNULL(liq_alloc_ship_c.clients,'')), ''),
                                                        NULLIF(TRIM(IFNULL(s2_client_c.name,'')), '')
                                                    )
                                                    ELSE NULLIF(TRIM(IFNULL(inv2c.shipment_clients,'')), '')
                                                  END AS client_name
                                             FROM client_payment_allocations ac
                                             LEFT JOIN invoice_refs inv2c ON inv2c.invoice_id=ac.invoice_id
                                             LEFT JOIN shipments s2c ON s2c.id=ac.shipment_id
                                             LEFT JOIN clients s2_client_c ON s2_client_c.id=s2c.client_id
                                             LEFT JOIN partner_liquidations pl_alloc_c ON pl_alloc_c.id=ac.liquidation_id AND IFNULL(pl_alloc_c.active,1)=1
                                             LEFT JOIN clients pl_alloc_client_c ON pl_alloc_client_c.id=pl_alloc_c.client_id
                                             LEFT JOIN liquidation_clients liq_alloc_ship_c ON liq_alloc_ship_c.shipment_id=ac.shipment_id
                                            WHERE IFNULL(ac.active,1)=1
                                              AND ac.payment_id=a.payment_id
                                     )
                                    WHERE client_name IS NOT NULL
                                      AND TRIM(client_name)<>''
                                    ORDER BY client_name
                             )
                       ) AS alloc_shipment_client_summary
                  FROM client_payment_allocations a
                   LEFT JOIN invoices i2 ON i2.id=a.invoice_id
                   LEFT JOIN invoice_refs inv2 ON inv2.invoice_id=a.invoice_id
                   LEFT JOIN shipments s2 ON s2.id=a.shipment_id
                   LEFT JOIN clients s2_client ON s2_client.id=s2.client_id
                   LEFT JOIN partner_liquidations pl_alloc ON pl_alloc.id=a.liquidation_id AND IFNULL(pl_alloc.active,1)=1
                   LEFT JOIN clients pl_alloc_client ON pl_alloc_client.id=pl_alloc.client_id
                   LEFT JOIN liquidation_clients liq_alloc_ship ON liq_alloc_ship.shipment_id=a.shipment_id
                  WHERE IFNULL(a.active,1)=1
                  GROUP BY a.payment_id
             ) al ON al.payment_id=p.id
             LEFT JOIN (
                 -- A payment can be fully recorded but still absent from the client situation
                 -- if it is not linked to a liquidation/invoice/shipment allocation. Keep this
                 -- amount separate so payment totals are not confused with liquidation coverage.
                 SELECT payment_id,
                        ROUND(SUM(IFNULL(covered_amount,0)),2) AS liquidation_covered
                   FROM v_liquidation_payment_coverage
                  GROUP BY payment_id
             ) lc ON lc.payment_id=p.id
             WHERE {' AND '.join(where)}
            ORDER BY IFNULL(p.date,'' ) ASC, p.id ASC
            """,
            tuple(params),
        )
        records: list[dict[str, Any]] = []
        for row in rows:
            record = dict(row)
            alloc_invoice_refs = [part.strip() for part in safe_str(record.get('alloc_invoice_nos')).split(',') if part.strip()]
            record['invoice_no'] = _compact_invoice_refs([record.get('invoice_no')] + alloc_invoice_refs)
            record['__search_text'] = _search_blob(
                record.get('payment_kind'),
                record.get('invoice_no'),
                record.get('trailer_no'),
                record.get('truck_no'),
                record.get('export_no'),
                record.get('allocation_summary'),
                record.get('bank_ref'),
                record.get('notes'),
            )
            records.append(record)
        return records

    def partner_records(self, kind: str) -> list[dict[str, Any]]:
        if kind == 'clients':
            rows = self.db.q(
                """
                SELECT c.id, IFNULL(c.name,'') AS name,
                       CASE WHEN IFNULL(c.is_partner,0)=1 OR LOWER(IFNULL(c.role,''))='partner' THEN 'Partenaire' ELSE 'Client' END AS type,
                       IFNULL(co.name,'') AS company,
                       IFNULL(c.phone,'') AS phone,
                       IFNULL(c.email,'') AS email,
                       IFNULL(c.country,'') AS country,
                       IFNULL(c.address,'') AS address,
                       IFNULL(c.city,'') AS city
                  FROM clients c
                  LEFT JOIN companies co ON co.id=c.company_id
                 WHERE IFNULL(c.active,1)=1
                 ORDER BY c.name
                """
            )
            return [dict(r) for r in rows]
        if kind == 'suppliers':
            rows = self.db.q(
                """
                SELECT s.id, IFNULL(s.name,'') AS name,
                       IFNULL(sc.label, IFNULL(s.category,'')) AS type,
                       IFNULL(co.name,'') AS company,
                       IFNULL(s.phone,'') AS phone,
                       IFNULL(s.email,'') AS email,
                       IFNULL(s.country,'') AS country,
                       IFNULL(s.address,'') AS address,
                       IFNULL(s.city,'') AS city
                  FROM suppliers s
                  LEFT JOIN companies co ON co.id=s.company_id
                  LEFT JOIN supplier_categories sc ON sc.id=s.category_id
                 WHERE IFNULL(s.active,1)=1
                 ORDER BY s.name
                """
            )
            return [dict(r) for r in rows]
        transporters_have_company = self.table_has_column('transporters', 'company_id')
        rows = self.db.q(
            f"""
            SELECT t.id, IFNULL(t.name,'') AS name,
                   'Transporteur' AS type,
                   {"IFNULL(co.name,'')" if transporters_have_company else "''"} AS company,
                   IFNULL(t.phone,'') AS phone,
                   '' AS email,
                   '' AS country,
                   '' AS address,
                   '' AS city
              FROM transporters t
              {"LEFT JOIN companies co ON co.id=t.company_id" if transporters_have_company else ""}
             WHERE IFNULL(t.active,1)=1
             ORDER BY t.name
            """
        )
        return [dict(r) for r in rows]


    # ------------------------------------------------------------------
    # Référentiels complémentaires / listes de configuration
    # ------------------------------------------------------------------
    def reference_config_specs(self) -> dict[str, dict[str, Any]]:
        return {
            'cities': {'label': 'Villes', 'table': 'cities', 'value_col': 'name'},
            'currencies': {'label': 'Devises', 'table': 'currencies', 'value_col': 'code'},
            'payment_methods': {'label': 'Paiement', 'table': 'payment_methods', 'value_col': 'label'},
            'units': {'label': 'Unités', 'table': 'units', 'value_col': 'code'},
            'expense_categories': {'label': 'Dépenses', 'table': 'expense_categories', 'value_col': 'label'},
            'shipment_statuses': {'label': 'Statuts', 'table': 'shipment_statuses', 'value_col': 'label'},
            'supplier_categories': {'label': 'Catégories fournisseurs', 'table': 'supplier_categories', 'value_col': 'label'},
            'brands': {'label': 'Marques', 'table': 'brands', 'value_col': 'label'},
            'clients_quick': {'label': 'Destinataires (Rapide)', 'table': 'clients', 'value_col': 'name', 'derived': True},
            'merchandise_types': {'label': 'Natures marchandise', 'ref_category': 'MERCHANDISE_TYPE'},
        }

    def reference_config_records(self, kind: str) -> list[dict[str, Any]]:
        spec = self.reference_config_specs().get(kind)
        if not spec:
            return []
        if spec.get('ref_category'):
            rows = self.db.q(
                "SELECT id, label AS value FROM reference_data WHERE category=? AND IFNULL(active,1)=1 ORDER BY label",
                (spec['ref_category'],),
            )
            out = [{'id': int(r['id']), 'value': safe_str(r['value'])} for r in rows]
            out.sort(key=lambda item: _natural_sort_key(item.get('value')))
            return out
        table = spec['table']
        col = spec['value_col']
        rows = self.db.q(
            f"SELECT id, {col} AS value FROM {table} WHERE IFNULL(active,1)=1 AND TRIM(IFNULL({col},''))<>'' ORDER BY {col}"
        )
        out = [{'id': int(r['id']), 'value': safe_str(r['value'])} for r in rows]
        out.sort(key=lambda item: _natural_sort_key(item.get('value')))
        return out

    def save_reference_config(self, kind: str, value: str, record_id: int | None = None) -> int:
        spec = self.reference_config_specs().get(kind)
        if not spec:
            raise ValueError('Référentiel inconnu.')
        if spec.get('derived'):
            raise ValueError('Ce référentiel est alimenté depuis les fiches principales.')
        value = safe_str(value).strip()
        if not value:
            raise ValueError('Valeur obligatoire.')
        nowts = now_iso()

        def reusable_id(existing) -> int | None:
            """Archived row holding the same value: labels are unique in the
            database, so adding the value again brings that row back."""
            if not existing or (record_id is not None and int(existing['id']) == int(record_id)):
                return None
            if int(existing['active'] or 0):
                raise ValueError('Cette valeur existe déjà.')
            if record_id is not None:
                raise ValueError("Cette valeur existe déjà parmi les valeurs supprimées. Ajoutez-la de nouveau au lieu de renommer celle-ci.")
            return int(existing['id'])

        if spec.get('ref_category'):
            category = spec['ref_category']
            archived_id = reusable_id(self.db.one(
                "SELECT id, IFNULL(active,1) AS active FROM reference_data WHERE category=? AND label=?",
                (category, value),
            ))
            if archived_id:
                self.db.exec("UPDATE reference_data SET active=1 WHERE id=?", (archived_id,))
                return archived_id
            if record_id:
                self.db.exec("UPDATE reference_data SET label=?, active=1 WHERE id=?", (value, int(record_id)))
                return int(record_id)
            return int(self.db.exec(
                "INSERT INTO reference_data(category,label,created_at,active) VALUES(?,?,?,1)",
                (category, value, nowts),
            ))
        table = spec['table']
        col = spec['value_col']
        archived_id = reusable_id(self.db.one(
            f"SELECT id, IFNULL(active,1) AS active FROM {table} WHERE {col}=? ORDER BY IFNULL(active,1) DESC, id LIMIT 1",
            (value,),
        ))
        if archived_id:
            self.db.exec(f"UPDATE {table} SET active=1 WHERE id=?", (archived_id,))
            return archived_id
        cols = set(self.db.table_columns(table))
        if record_id:
            set_bits = [f"{col}=?", 'active=1']
            vals = [value]
            if 'label' in cols and col != 'label':
                set_bits.append('label=?'); vals.append(value)
            if 'name' in cols and col != 'name' and table == 'cities':
                set_bits.append('name=?'); vals.append(value)
            if 'updated_at' in cols:
                set_bits.append('updated_at=?'); vals.append(nowts)
            vals.append(int(record_id))
            self.db.exec(f"UPDATE {table} SET {', '.join(set_bits)} WHERE id=?", tuple(vals))
            return int(record_id)
        fields = [col]
        vals = [value]
        if 'label' in cols and col != 'label':
            fields.append('label'); vals.append(value)
        if 'name' in cols and col != 'name' and table == 'cities':
            fields.append('name'); vals.append(value)
        if 'created_at' in cols:
            fields.append('created_at'); vals.append(nowts)
        if 'updated_at' in cols:
            fields.append('updated_at'); vals.append(nowts)
        if 'active' in cols:
            fields.append('active'); vals.append(1)
        qmarks = ','.join('?' for _ in fields)
        return int(self.db.exec(f"INSERT INTO {table}({','.join(fields)}) VALUES({qmarks})", tuple(vals)))

    def deactivate_reference_config(self, kind: str, record_id: int) -> None:
        spec = self.reference_config_specs().get(kind)
        if not spec:
            raise ValueError('Référentiel inconnu.')
        if spec.get('derived'):
            raise ValueError('Ce référentiel est alimenté depuis les fiches principales.')
        if spec.get('ref_category'):
            self.db.exec("UPDATE reference_data SET active=0 WHERE id=?", (int(record_id),))
            return
        table = spec['table']
        self.db.exec(f"UPDATE {table} SET active=0 WHERE id=?", (int(record_id),))

    def supplier_invoice_records(self, search: str = '', company: str = 'Toutes', supplier: str = 'Tous') -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(si.active,1)=1"]
        if company and not _is_all_token(company):
            where.append('co.name=?')
            params.append(company)
        if supplier and not _is_all_token(supplier):
            where.append('s.name=?')
            params.append(supplier)
        if search:
            like = f"%{search.strip()}%"
            where.append("(IFNULL(si.reference,'') LIKE ? OR IFNULL(s.name,'') LIKE ? OR IFNULL(d.reference,'') LIKE ?)")
            params.extend([like, like, like])
        rows = self.db.q(
            f"""
            SELECT si.id,
                   IFNULL(si.date,'') AS date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(s.name,'') AS supplier,
                   IFNULL(si.reference,'') AS reference,
                   IFNULL(cu.code,'') AS currency,
                   ROUND(IFNULL(si.total,0),2) AS total,
                   ROUND(IFNULL((SELECT SUM(amount) FROM supplier_invoice_payments sp WHERE sp.supplier_invoice_id=si.id AND IFNULL(sp.active,1)=1),0),2) AS paid,
                   ROUND(IFNULL(si.total,0) - IFNULL((SELECT SUM(amount) FROM supplier_invoice_payments sp WHERE sp.supplier_invoice_id=si.id AND IFNULL(sp.active,1)=1),0),2) AS due,
                   IFNULL(d.reference,'') AS dossier,
                   IFNULL(si.notes,'') AS notes
              FROM supplier_invoices si
              JOIN suppliers s ON s.id=si.supplier_id
              LEFT JOIN companies co ON co.id=si.company_id
              LEFT JOIN currencies cu ON cu.id=si.currency_id
              LEFT JOIN dossiers d ON d.id=si.dossier_id
             WHERE {' AND '.join(where)}
             ORDER BY IFNULL(si.date,'' ) DESC, si.id DESC
            """,
            tuple(params),
        )
        return [dict(r) for r in rows]

    def supplier_payment_records(self, search: str = '', supplier: str = 'Tous') -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(sp.active,1)=1"]
        if supplier and not _is_all_token(supplier):
            where.append('s.name=?')
            params.append(supplier)
        if search:
            like = f"%{search.strip()}%"
            where.append("(IFNULL(si.reference,'') LIKE ? OR IFNULL(s.name,'') LIKE ? OR IFNULL(sp.notes,'') LIKE ? OR IFNULL(sp.bank_ref,'') LIKE ?)")
            params.extend([like, like, like, like])
        rows = self.db.q(
            f"""
            SELECT sp.id,
                   IFNULL(sp.date,'') AS date,
                   IFNULL(s.name,'') AS supplier,
                   IFNULL(si.reference,'') AS reference,
                   IFNULL(cu.code,'') AS currency,
                   ROUND(IFNULL(sp.amount,0),2) AS amount,
                   IFNULL(sp.method,'') AS method,
                   IFNULL(sp.bank_ref,'') AS bank_ref,
                   IFNULL(d.reference,'') AS dossier,
                   IFNULL(sp.notes,'') AS notes,
                   sp.supplier_invoice_id
              FROM supplier_invoice_payments sp
              JOIN supplier_invoices si ON si.id=sp.supplier_invoice_id
              JOIN suppliers s ON s.id=si.supplier_id
              LEFT JOIN currencies cu ON cu.id=sp.currency_id
              LEFT JOIN dossiers d ON d.id=sp.dossier_id
             WHERE {' AND '.join(where)}
             ORDER BY IFNULL(sp.date,'' ) DESC, sp.id DESC
            """,
            tuple(params),
        )
        return [dict(r) for r in rows]

    def expense_records(self, search: str = '', company: str = 'Toutes') -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(e.active,1)=1"]
        if company and not _is_all_token(company):
            where.append('co.name=?')
            params.append(company)
        if search:
            like = f"%{search.strip()}%"
            where.append("(IFNULL(s.name,'') LIKE ? OR IFNULL(ec.label,'') LIKE ? OR IFNULL(e.notes,'') LIKE ? OR IFNULL(e.bank_ref,'') LIKE ?)")
            params.extend([like, like, like, like])
        rows = self.db.q(
            f"""
            SELECT e.id,
                   IFNULL(e.date,'') AS date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(ec.label,'') AS category,
                   IFNULL(s.name,'') AS supplier,
                   IFNULL(cu.code,'') AS currency,
                   ROUND(IFNULL(e.amount,0),2) AS amount,
                   ROUND(IFNULL(e.paid_amount,0),2) AS paid_amount,
                   IFNULL(pm.label,'') AS method,
                   IFNULL(e.bank_ref,'') AS bank_ref,
                   IFNULL(e.notes,'') AS notes
              FROM expenses e
              LEFT JOIN companies co ON co.id=e.company_id
              LEFT JOIN suppliers s ON s.id=e.supplier_id
              LEFT JOIN expense_categories ec ON ec.id=e.category_id
              LEFT JOIN currencies cu ON cu.id=e.currency_id
              LEFT JOIN payment_methods pm ON pm.id=e.method_id
             WHERE {' AND '.join(where)}
             ORDER BY IFNULL(e.date,'' ) DESC, e.id DESC
            """,
            tuple(params),
        )
        return [dict(r) for r in rows]

    def customs_records(self, search: str = '', company: str = 'Toutes', client: str = 'Tous') -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(cc.active,1)=1"]
        if company and not _is_all_token(company):
            where.append('co.name=?')
            params.append(company)
        if client and not _is_all_token(client):
            where.append('cl.name=?')
            params.append(client)
        if search:
            like = f"%{search.strip()}%"
            where.append("(IFNULL(cc.invoice_no,'') LIKE ? OR IFNULL(cl.name,'') LIKE ? OR IFNULL(s.name,'') LIKE ? OR IFNULL(cc.trailer_no,'') LIKE ?)")
            params.extend([like, like, like, like])
        rows = self.db.q(
            f"""
            SELECT cc.id,
                   IFNULL(cc.date,'') AS date,
                   IFNULL(co.name,'') AS company,
                   IFNULL(cl.name,'') AS client,
                   IFNULL(cc.trailer_no,'') AS trailer_no,
                   IFNULL(s.name,'') AS supplier,
                   IFNULL(cc.invoice_no,'') AS invoice_no,
                   IFNULL(cc.invoice_date,'') AS invoice_date,
                   IFNULL(cu.code,'') AS currency,
                   ROUND(IFNULL(cc.amount,0),2) AS amount,
                   ROUND(IFNULL(cc.tva_auto_amount,0),2) AS tva_auto_amount,
                   IFNULL(cc.notes,'') AS notes,
                   IFNULL(cc.supplier_invoice_id,'') AS supplier_invoice_id
              FROM customs_clearances cc
              LEFT JOIN companies co ON co.id=cc.company_id
              LEFT JOIN clients cl ON cl.id=cc.client_id
              LEFT JOIN suppliers s ON s.id=cc.supplier_id
              LEFT JOIN currencies cu ON cu.id=cc.currency_id
             WHERE {' AND '.join(where)}
             ORDER BY IFNULL(cc.date,'' ) ASC, cc.id ASC
            """,
            tuple(params),
        )
        return [dict(r) for r in rows]

    def dossier_records(self, search: str = '') -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(d.active,1)=1"]
        if search:
            like = f"%{search.strip()}%"
            where.append("(IFNULL(d.reference,'') LIKE ? OR IFNULL(d.type,'') LIKE ? OR IFNULL(d.partner_type,'') LIKE ? OR IFNULL(d.notes,'') LIKE ?)")
            params.extend([like, like, like, like])
        rows = self.db.q(
            f"""
            SELECT d.id,
                   IFNULL(d.reference,'') AS reference,
                   IFNULL(d.date,'') AS date,
                   IFNULL(d.type,'') AS type,
                   IFNULL(d.partner_type,'') AS partner_type,
                   IFNULL(d.notes,'') AS notes,
                   CASE
                        WHEN LOWER(IFNULL(d.partner_type,''))='supplier' THEN IFNULL(s.name,'')
                        WHEN LOWER(IFNULL(d.partner_type,''))='client' THEN IFNULL(c.name,'')
                        ELSE ''
                   END AS partner_name
              FROM dossiers d
              LEFT JOIN suppliers s ON LOWER(IFNULL(d.partner_type,''))='supplier' AND s.id=d.partner_id
              LEFT JOIN clients c ON LOWER(IFNULL(d.partner_type,''))='client' AND c.id=d.partner_id
             WHERE {' AND '.join(where)}
             ORDER BY IFNULL(d.date,'' ) DESC, d.id DESC
            """,
            tuple(params),
        )
        return [dict(r) for r in rows]

    # Coverage analysis must be keyed by partner_liquidations.id.
    # trailer_no/remorque is display-only and must never drive accounting joins.
    def liquidation_records(
        self,
        search: str = '',
        company: str = 'Toutes',
        client: str = 'Tous',
        partner: str = 'Tous',
        payment_status: str = 'Tous',
        record_id: int | None = None,
    ) -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(pl.active,1)=1"]
        if record_id is not None:
            where.append('pl.id=?')
            params.append(int(record_id))
        if company and not _is_all_token(company):
            where.append('co.name=?')
            params.append(company)
        if client and not _is_all_token(client):
            where.append('cl.name=?')
            params.append(client)
        if partner and not _is_all_token(partner):
            where.append('par.name=?')
            params.append(partner)
        search_cond = ''
        if search:
            like = f"%{search.strip()}%"
            search_cond = " WHERE (IFNULL(partner,'') LIKE ? OR IFNULL(client,'') LIKE ? OR IFNULL(partner_ref,'') LIKE ? OR IFNULL(export_no,'') LIKE ? OR IFNULL(trailer_no,'') LIKE ? OR IFNULL(invoice_no,'') LIKE ?)"
            params.extend([like, like, like, like, like, like])
        rows = self.db.q(
            f"""
            WITH liq_base AS (
                SELECT pl.id,
                       IFNULL(pl.doc_date,'') AS doc_date,
                       IFNULL(co.name,'') AS company,
                       IFNULL(par.name,'') AS partner,
                       IFNULL(cl.name,'') AS client,
                       IFNULL(s.export_no,'') AS export_no,
                       IFNULL(s.trailer_no,'') AS trailer_no,
                       IFNULL(pl.partner_ref,'') AS partner_ref,
                       IFNULL(cu.code,'') AS currency,
                       ROUND((IFNULL(pl.gross_sales,0) - (IFNULL(pl.gross_sales,0) * IFNULL(pl.commercial_discount_rate,0) / 100.0) - IFNULL(pl.manual_fees,0) + IFNULL(pl.tva_amount,0)),2) AS gross_sales,
                       ROUND(
                           CASE
                               WHEN (IFNULL(pl.other_fees,0) - IFNULL(pl.manual_fees,0)) < 0 THEN 0
                               ELSE (IFNULL(pl.other_fees,0) - IFNULL(pl.manual_fees,0))
                           END,
                           2
                       ) AS customs_amount,
                       ROUND(IFNULL(pl.commission_amount,0),2) AS commission_amount,
                       ROUND(IFNULL(pl.other_fees,0),2) AS other_fees,
                       ROUND(IFNULL(pl.tva_amount,0),2) AS tva_amount,
                       ROUND(IFNULL(pl.tva_add_amount,0),2) AS tva_add_amount,
                       ROUND(IFNULL(pl.net_amount,0),2) AS net_amount,
                       IFNULL((
                           SELECT COUNT(*)
                             FROM partner_liquidations pl2
                            WHERE pl2.shipment_id=pl.shipment_id
                              AND IFNULL(pl2.active,1)=1
                       ),0) AS shipment_liquidation_count,
                       IFNULL(pl.notes,'') AS notes
                  FROM partner_liquidations pl
                  LEFT JOIN companies co ON co.id=pl.company_id
                  LEFT JOIN clients par ON par.id=pl.partner_id
                  LEFT JOIN clients cl ON cl.id=pl.client_id
                  LEFT JOIN shipments s ON s.id=pl.shipment_id
                  LEFT JOIN currencies cu ON cu.id=pl.currency_id
                 WHERE {' AND '.join(where)}
            ),
            invoice_candidates AS (
                SELECT vic.liquidation_id,
                       vic.invoice_id,
                       vic.source_priority,
                       MIN(vic.source_priority) OVER (PARTITION BY vic.liquidation_id) AS best_source_priority,
                       ROUND(IFNULL(pl.net_amount,0),2) AS basis,
                       SUM(ROUND(IFNULL(pl.net_amount,0),2)) OVER (PARTITION BY vic.invoice_id) AS basis_total,
                       COUNT(*) OVER (PARTITION BY vic.invoice_id) AS liquidation_count
                  FROM v_liquidation_invoice_coverage vic
                  JOIN partner_liquidations pl ON pl.id=vic.liquidation_id
                 WHERE IFNULL(pl.active,1)=1
                   AND IFNULL(vic.advance_only,0)=0
            ),
            invoice_basis AS (
                SELECT liquidation_id,
                       invoice_id,
                       basis,
                       basis_total,
                       liquidation_count
                  FROM invoice_candidates
                 WHERE source_priority=best_source_priority
            ),
            invoice_rollup AS (
                SELECT ib.liquidation_id,
                       ROUND(SUM(
                           CASE
                               WHEN IFNULL(ib.basis_total,0) > 0 THEN IFNULL(i.total_ttc,0) * IFNULL(ib.basis,0) / ib.basis_total
                               WHEN IFNULL(ib.liquidation_count,0) > 0 THEN IFNULL(i.total_ttc,0) / ib.liquidation_count
                               ELSE IFNULL(i.total_ttc,0)
                           END
                       ), 2) AS invoice_total,
                       REPLACE(GROUP_CONCAT(DISTINCT NULLIF(TRIM(IFNULL(i.invoice_no,'')),'')), ',', ' | ') AS invoice_refs,
                       REPLACE(GROUP_CONCAT(DISTINCT NULLIF(TRIM(IFNULL(ist.label,'')),'')), ',', ' | ') AS invoice_statuses,
                       COUNT(DISTINCT NULLIF(TRIM(IFNULL(ist.label,'')),'')) AS invoice_status_count
                  FROM invoice_basis ib
                  JOIN invoices i ON i.id=ib.invoice_id
                  LEFT JOIN invoice_statuses ist ON ist.id=i.status_id
                 GROUP BY ib.liquidation_id
            ),
            advance_rollup AS (
                SELECT vac.liquidation_id,
                       ROUND(SUM(IFNULL(vac.allocated_amount,0)),2) AS advance_allocated,
                       REPLACE(GROUP_CONCAT(DISTINCT NULLIF(TRIM(IFNULL(ai.invoice_no,'')),'')), ',', ' | ') AS advance_invoice_refs
                  FROM v_liquidation_advance_coverage vac
                  LEFT JOIN invoices ai ON ai.id=vac.advance_invoice_id
                 GROUP BY vac.liquidation_id
            ),
            payment_rollup AS (
                SELECT vpc.liquidation_id,
                       ROUND(SUM(IFNULL(vpc.covered_amount,0)),2) AS payment_covered
                  FROM v_liquidation_payment_coverage vpc
                 GROUP BY vpc.liquidation_id
            ),
            payment_detail_rollup AS (
                SELECT liquidation_id,
                       GROUP_CONCAT(detail, ' | ') AS payment_detail
                  FROM (
                        SELECT vpc.liquidation_id,
                               'Paiement ' || COALESCE(NULLIF(TRIM(IFNULL(p.date,'')),''), '#' || vpc.payment_id)
                               || ' : ' || printf('%.2f', IFNULL(vpc.covered_amount,0))
                               || CASE
                                      WHEN TRIM(IFNULL(i.invoice_no,''))<>'' THEN ' (' || TRIM(IFNULL(i.invoice_no,'')) || ')'
                                      ELSE ''
                                  END AS detail
                          FROM v_liquidation_payment_coverage vpc
                          LEFT JOIN payments p ON p.id=vpc.payment_id
                          LEFT JOIN invoices i ON i.id=COALESCE(vpc.invoice_id, p.invoice_id)
                         WHERE IFNULL(vpc.covered_amount,0) > 0.000001
                         ORDER BY vpc.liquidation_id, IFNULL(p.date,''), vpc.payment_id
                  )
                 GROUP BY liquidation_id
            ),
            advance_detail_rollup AS (
                SELECT liquidation_id,
                       GROUP_CONCAT(detail, ' | ') AS advance_detail
                  FROM (
                        SELECT vac.liquidation_id,
                               'Acompte ' || COALESCE(NULLIF(TRIM(IFNULL(ai.invoice_no,'')),''), '#' || vac.advance_invoice_id)
                               || ' : ' || printf('%.2f', IFNULL(vac.allocated_amount,0)) AS detail
                          FROM v_liquidation_advance_coverage vac
                          LEFT JOIN invoices ai ON ai.id=vac.advance_invoice_id
                         WHERE IFNULL(vac.allocated_amount,0) > 0.000001
                         ORDER BY vac.liquidation_id, IFNULL(ai.invoice_no,''), vac.advance_invoice_id
                  )
                 GROUP BY liquidation_id
            ),
            review_rollup AS (
                SELECT liquidation_id,
                       COUNT(DISTINCT source_table || ':' || source_id) AS manual_review_count,
                       REPLACE(GROUP_CONCAT(DISTINCT review_reason), ',', ' | ') AS manual_review_reasons
                  FROM v_liquidation_manual_review
                 GROUP BY liquidation_id
            ),
            calc AS (
                SELECT lb.*,
                       ROUND(IFNULL(ir.invoice_total,0),2) AS invoice_total,
                       ROUND(IFNULL(ar.advance_allocated,0),2) AS advance_allocated,
                       ROUND(IFNULL(pr.payment_covered,0),2) AS payment_covered,
                       IFNULL(rr.manual_review_count,0) AS manual_review_count,
                       IFNULL(rr.manual_review_reasons,'') AS manual_review_reasons,
                       IFNULL(pdr.payment_detail,'') AS payment_detail,
                       IFNULL(adr.advance_detail,'') AS advance_detail,
                       COALESCE(NULLIF(IFNULL(ir.invoice_refs,''),''), NULLIF(IFNULL(ar.advance_invoice_refs,''),''), '') AS invoice_no,
                       CASE
                           WHEN IFNULL(rr.manual_review_count,0) > 0 THEN 'À vérifier'
                           WHEN IFNULL(ir.invoice_total,0) <= 0.000001 AND IFNULL(ar.advance_allocated,0) > 0.000001 THEN 'Avance affectée'
                           WHEN IFNULL(ir.invoice_status_count,0) > 1 THEN 'Multiple'
                           ELSE IFNULL(ir.invoice_statuses,'')
                       END AS invoice_status
                  FROM liq_base lb
                  LEFT JOIN invoice_rollup ir ON ir.liquidation_id=lb.id
                  LEFT JOIN advance_rollup ar ON ar.liquidation_id=lb.id
                  LEFT JOIN payment_rollup pr ON pr.liquidation_id=lb.id
                  LEFT JOIN payment_detail_rollup pdr ON pdr.liquidation_id=lb.id
                  LEFT JOIN advance_detail_rollup adr ON adr.liquidation_id=lb.id
                  LEFT JOIN review_rollup rr ON rr.liquidation_id=lb.id
            ),
            final_rows AS (
                SELECT id,
                       doc_date,
                       company,
                       partner,
                       client,
                       export_no,
                       trailer_no,
                       partner_ref,
                       currency,
                       gross_sales,
                       customs_amount,
                       commission_amount,
                       other_fees,
                       tva_amount,
                       tva_add_amount,
                       net_amount,
                       shipment_liquidation_count,
                       invoice_total,
                       invoice_no,
                       invoice_status,
                       notes,
                       advance_allocated,
                       payment_covered,
                       payment_detail,
                       advance_detail,
                       manual_review_count,
                       manual_review_reasons,
                       ROUND(
                           CASE
                               WHEN IFNULL(invoice_total,0) > 0.000001 THEN IFNULL(invoice_total,0)
                               ELSE IFNULL(net_amount,0)
                           END,
                           2
                       ) AS collection_target_amount,
                       ROUND(
                           IFNULL(net_amount,0) - (
                               CASE
                                   WHEN IFNULL(invoice_total,0) > 0.000001 THEN IFNULL(invoice_total,0)
                                   ELSE IFNULL(net_amount,0)
                               END
                           ),
                           2
                       ) AS liquidation_invoice_gap,
                       ROUND(payment_covered,2) AS transfers_total,
                       ROUND(
                           CASE
                               WHEN (
                                   CASE
                                       WHEN IFNULL(invoice_total,0) > 0.000001 THEN IFNULL(invoice_total,0)
                                       ELSE IFNULL(net_amount,0)
                                   END
                               ) - IFNULL(payment_covered,0) < 0 THEN 0
                               WHEN IFNULL(payment_covered,0) > 0.000001 AND (
                                   CASE
                                       WHEN IFNULL(invoice_total,0) > 0.000001 THEN IFNULL(invoice_total,0)
                                       ELSE IFNULL(net_amount,0)
                                   END
                               ) - IFNULL(payment_covered,0) <= 3.0 THEN 0
                               ELSE (
                                   CASE
                                       WHEN IFNULL(invoice_total,0) > 0.000001 THEN IFNULL(invoice_total,0)
                                       ELSE IFNULL(net_amount,0)
                                   END
                               ) - IFNULL(payment_covered,0)
                           END,
                           2
                       ) AS transfer_due
                  FROM calc
            )
            SELECT id,
                   doc_date,
                   company,
                   partner,
                   client,
                   export_no,
                   trailer_no,
                   partner_ref,
                   currency,
                   gross_sales,
                   customs_amount,
                   commission_amount,
                   other_fees,
                   tva_amount,
                   tva_add_amount,
                   net_amount,
                   invoice_total,
                   collection_target_amount,
                   liquidation_invoice_gap,
                   advance_allocated,
                   transfers_total,
                   transfer_due,
                   payment_detail,
                   advance_detail,
                   invoice_no,
                   invoice_status,
                   CASE
                       WHEN IFNULL(shipment_liquidation_count,0) > 1 AND IFNULL(customs_amount,0) > 0.000001
                       THEN 'Dédouanement lié à une expédition fractionnée'
                       ELSE ''
                   END AS customs_note,
                   CASE
                       WHEN IFNULL(manual_review_count,0) > 0 THEN 'À vérifier'
                       WHEN IFNULL(transfer_due,0) <= 0.000001 THEN 'Payée'
                       WHEN IFNULL(transfers_total,0) > 0.000001 THEN 'Partielle'
                       ELSE 'Non Payée'
                   END AS payment_status,
                   notes
              FROM final_rows
              {search_cond}
             ORDER BY IFNULL(doc_date,'' ) ASC, id ASC
            """,
            tuple(params),
        )
        records = [dict(r) for r in rows]
        filter_kind = _payment_status_filter_kind(payment_status)
        if filter_kind == 'paid':
            records = [
                r for r in records
                if float(r.get('transfer_due') or 0) <= EPS_PAYMENT and _normalized_token(r.get('payment_status')).startswith('pay')
            ]
        elif filter_kind == 'unpaid':
            records = [r for r in records if float(r.get('transfer_due') or 0) > EPS_PAYMENT]
        return records

    def liquidation_form_options(self, record_id: int | None = None) -> dict[str, Any]:
        trailers = self.available_liquidation_trailers(record_id)
        invoices = []
        for r in self.db.q(
            """
            SELECT i.id, IFNULL(i.invoice_no,'') AS invoice_no, IFNULL(cl.name,'') AS client_name,
                   IFNULL(co.name,'') AS company_name, IFNULL(cu.code,'') AS currency_code
              FROM invoices i
              LEFT JOIN clients cl ON cl.id=i.client_id
              LEFT JOIN companies co ON co.id=i.company_id
              LEFT JOIN currencies cu ON cu.id=i.currency_id
             WHERE IFNULL(i.active,1)=1
             ORDER BY i.date DESC, i.id DESC
            """
        ):
            invoices.append({
                'id': int(r['id']),
                'invoice_no': safe_str(r['invoice_no']),
                'client_name': safe_str(r['client_name']),
                'company_name': safe_str(r['company_name']),
                'currency_code': safe_str(r['currency_code']),
                'label': f"{safe_str(r['invoice_no'])} | {safe_str(r['client_name'])} | {safe_str(r['company_name'])} | {safe_str(r['currency_code'])}",
            })
        invoices.sort(
            key=lambda item: (
                _natural_sort_key(item.get('invoice_no') or ''),
                _natural_sort_key(item.get('company_name') or ''),
                _natural_sort_key(item.get('client_name') or ''),
            )
        )
        return {
            'companies': self.company_names(),
            'partners': self.partner_names(),
            'clients': _sorted_unique_strings(self.client_names() + self.partner_names()),
            'currencies': self.currency_codes(),
            'trailers': trailers,
            'invoices': invoices,
            'expense_categories': self.expense_category_labels(),
        }

    def liquidation_record_by_id(self, record_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT pl.*, IFNULL(co.name,'') AS company_name, IFNULL(par.name,'') AS partner_name, IFNULL(cl.name,'') AS client_name,
                   IFNULL(cu.code,'') AS currency_code, IFNULL(i.invoice_no,'') AS invoice_no,
                   IFNULL(s.export_no,'') AS export_no, IFNULL(s.trailer_no,'') AS trailer_no, IFNULL(s.sale_mode,'') AS shipment_sale_mode
              FROM partner_liquidations pl
              LEFT JOIN companies co ON co.id=pl.company_id
              LEFT JOIN clients par ON par.id=pl.partner_id
              LEFT JOIN clients cl ON cl.id=pl.client_id
              LEFT JOIN currencies cu ON cu.id=pl.currency_id
              LEFT JOIN invoices i ON i.id=pl.invoice_id
              LEFT JOIN shipments s ON s.id=pl.shipment_id
             WHERE pl.id=?
            """,
            (int(record_id),),
        )
        if not row:
            return None
        data = dict(row)
        data['sale_date'] = safe_str(data.get('doc_date')).strip()
        try:
            data.update(self.db.liquidation_financial_snapshot(int(record_id)))
        except Exception:
            pass
        sale_lines = []
        for r in self.db.q(
            """
            SELECT l.*, IFNULL(c.name,'') AS final_client_name
              FROM partner_liquidation_sale_lines l
              LEFT JOIN clients c ON c.id=l.final_client_id
             WHERE l.liquidation_id=? AND IFNULL(l.active,1)=1
             ORDER BY l.id
            """,
            (int(record_id),),
        ):
            sale_lines.append(dict(r))
        fee_lines = []
        for r in self.db.q(
            """
            SELECT f.*, IFNULL(ec.label,'') AS category_label
              FROM partner_liquidation_fee_lines f
              LEFT JOIN expense_categories ec ON ec.id=f.category_id
             WHERE f.liquidation_id=? AND IFNULL(f.active,1)=1
             ORDER BY f.id
            """,
            (int(record_id),),
        ):
            fee_lines.append(dict(r))
        transfers = []
        for r in self.db.q(
            """
            SELECT tr.*, IFNULL(cu.code,'') AS currency_code
              FROM partner_liquidation_transfers tr
              LEFT JOIN currencies cu ON cu.id=tr.currency_id
             WHERE tr.liquidation_id=? AND IFNULL(tr.active,1)=1
             ORDER BY tr.id DESC
            """,
            (int(record_id),),
        ):
            transfers.append(dict(r))
        data['sale_lines'] = sale_lines
        data['fee_lines'] = fee_lines
        data['transfers'] = transfers
        return data

    def save_liquidation(self, payload: dict[str, Any], mode: str = 'add', record_id: int | None = None) -> int:
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row('partner_liquidations', record_id, 'Liquidation introuvable ou supprimée.')
        clients = self.active_clients_map(None)
        company_id = self._reference_id('companies', 'name', payload.get('company_name'), self.active_company_map(), current.get('company_id'))
        partner_id = self._reference_id('clients', 'name', payload.get('partner_name'), self.active_clients_map(True), current.get('partner_id'))
        client_id = self._reference_id('clients', 'name', payload.get('client_name'), clients, current.get('client_id'))
        currency_id = self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))
        shipment_id = self._to_int(payload.get('shipment_id'))
        # A payload that says nothing about the invoice must not break the link.
        invoice_id = self._to_int(payload.get('invoice_id') if 'invoice_id' in payload else current.get('invoice_id'))
        if invoice_id and not self.db.one("SELECT id FROM invoices WHERE id=? AND IFNULL(active,1)=1", (int(invoice_id),)):
            invoice_id = None

        shipment_sale_mode = ''
        if shipment_id:
            try:
                shipment_sale_mode = safe_str(self.db.val("SELECT sale_mode FROM shipments WHERE id=?", (int(shipment_id),)) or '').strip()
            except Exception:
                shipment_sale_mode = ''

        raw_sale_mode = safe_str(payload.get('sale_mode')).strip() or shipment_sale_mode
        normalized_sale_mode = raw_sale_mode.lower()
        is_direct_sale = normalized_sale_mode.startswith('dir')
        is_consignation_sale = normalized_sale_mode.startswith('con')
        split_info = self.shipment_split_remaining(shipment_id, exclude_liquidation_id=(int(record_id or 0) if mode != 'add' else None))
        is_split_shipment = bool(split_info['multi_final_clients_enabled'])
        if not is_direct_sale and not is_consignation_sale:
            if partner_id:
                is_consignation_sale = True
            else:
                is_direct_sale = True

        if not company_id or not currency_id:
            raise ValueError('Société et devise sont obligatoires.')
        if is_direct_sale:
            partner_id = None
            if not client_id:
                raise ValueError('Client obligatoire pour une liquidation en vente directe.')
        else:
            if not partner_id:
                raise ValueError('Partenaire obligatoire pour une liquidation en consignation.')
        if is_split_shipment:
            if not is_consignation_sale:
                raise ValueError("Cette exp\u00e9dition multi-clients doit rester en consignation.")
            if not client_id:
                raise ValueError("Client final obligatoire pour une liquidation li\u00e9e \u00e0 plusieurs clients finaux.")
            allowed_client_ids = {int(x) for x in split_info.get('allowed_final_client_ids') or [] if self._to_int(x)}
            if allowed_client_ids and int(client_id) not in allowed_client_ids:
                raise ValueError("Le client s\u00e9lectionn\u00e9 n'est pas autoris\u00e9 pour cette exp\u00e9dition.")

        doc_date = safe_str(payload.get('sale_date')).strip() or safe_str(payload.get('doc_date')).strip() or today_ymd()
        sale_lines_payload = payload.get('sale_lines') or []
        # A payload that says nothing about the fee lines leaves them unchanged.
        fee_lines_payload = payload.get('fee_lines')
        gross_sales = self._to_float(payload.get('gross_sales')) or 0.0
        sales_sum = 0.0
        has_sale_lines = False
        has_vente_line = False
        split_boxes = 0.0
        split_net_weight = 0.0
        split_gross_weight = 0.0
        for line in sale_lines_payload:
            line_amount = self._to_float(line.get('amount')) or 0.0
            sales_sum += line_amount
            has_sale_lines = True
            raw_line_type = safe_str(line.get('line_type')).strip().upper()
            if raw_line_type in {'DEDUCTION', 'CREDIT', 'AVOIR'}:
                continue
            has_vente_line = True
            split_boxes += float(self._to_int(line.get('boxes')) or 0)
            split_net_weight += float(self._to_float(line.get('net_weight')) or 0.0)
            split_gross_weight += float(self._to_float(line.get('gross_weight')) or 0.0)
        if has_sale_lines:
            gross_sales = sales_sum
        commission_rate = self._to_float(payload.get('commission_rate'))
        if commission_rate is None:
            commission_rate = 0.0 if is_direct_sale else 3.0
        commercial_discount_rate = self._to_float(payload.get('commercial_discount_rate'))
        if commercial_discount_rate is None or commercial_discount_rate < 0:
            commercial_discount_rate = 10.0
        tva_amount = self._to_float(payload.get('tva_amount')) or 0.0
        tva_add_amount = 0.0
        partner_ref = safe_str(payload.get('partner_ref')).strip() or None
        notes = safe_str(payload.get('notes')).strip() or None
        nowts = now_iso()

        if shipment_id and not is_split_shipment:
            row = self.db.one(
                "SELECT id FROM partner_liquidations WHERE shipment_id=? AND IFNULL(active,1)=1 AND (?='add' OR id<>?)",
                (int(shipment_id), mode, int(record_id or 0)),
            )
            if row:
                raise ValueError('Cette remorque possède déjà une liquidation active.')

        if not has_vente_line and not is_split_shipment:
            raise ValueError("La ligne « Vente » est obligatoire dans une liquidation.")
        if is_split_shipment:
            if not has_vente_line:
                raise ValueError("Ajoutez au moins une ligne de vente pour r\u00e9partir cette exp\u00e9dition.")
            total_boxes = float(split_info.get('total_boxes') or 0.0)
            if total_boxes > EPS_PAYMENT:
                if split_boxes <= EPS_PAYMENT:
                    raise ValueError("Renseignez le nombre de colis dans les lignes de vente.")
            elif split_boxes <= EPS_PAYMENT and split_net_weight <= EPS_PAYMENT:
                raise ValueError("Renseignez des colis ou un poids net dans les lignes de vente.")
            remaining_boxes = float(split_info.get('remaining_boxes') or 0.0)
            remaining_net_weight = float(split_info.get('remaining_net_weight') or 0.0)
            remaining_gross_weight = float(split_info.get('remaining_gross_weight') or 0.0)
            if total_boxes > EPS_PAYMENT:
                remaining_net_weight = 0.0
                remaining_gross_weight = 0.0
            if remaining_boxes > EPS_PAYMENT and split_boxes - remaining_boxes > EPS_PAYMENT:
                raise ValueError(f"Les colis saisis d\u00e9passent le reste disponible ({money(remaining_boxes)}).")
            if remaining_net_weight > EPS_PAYMENT and split_net_weight - remaining_net_weight > EPS_PAYMENT:
                raise ValueError(f"Le poids net saisi d\u00e9passe le reste disponible ({money(remaining_net_weight)} Kg).")
            if remaining_gross_weight > EPS_PAYMENT and split_gross_weight > EPS_PAYMENT and split_gross_weight - remaining_gross_weight > EPS_PAYMENT:
                raise ValueError(f"Le poids brut saisi d\u00e9passe le reste disponible ({money(remaining_gross_weight)} Kg).")

        manual_fees = self._to_float(payload.get('manual_fees'))
        if manual_fees is None:
            manual_fees = 0.0
            for line in fee_lines_payload or []:
                manual_fees += self._to_float(line.get('amount')) or 0.0
        other_manual_fees = self._to_float(payload.get('other_manual_fees')) or 0.0
        # Remorque numbers can repeat across companies/clients.  Customs must
        # follow shipment_id; after saving sale lines, the final recompute can
        # allocate shipment customs across split liquidations by colis.
        customs_amount = self.db.get_customs_total_for_shipment(shipment_id)
        amounts = self.db.compute_liquidation_amounts(
            gross_sales,
            commission_rate,
            manual_fees,
            customs_amount,
            tva_amount,
            commercial_discount_rate,
            tva_add_amount,
            other_manual_fees=other_manual_fees,
        )
        vals = (
            company_id, partner_id, client_id, shipment_id, invoice_id, partner_ref, doc_date, currency_id,
            float(amounts['gross_sales']), float(amounts['commercial_discount_rate']), float(amounts['commission_rate']), float(amounts['commission_amount']),
            float(amounts['manual_fee_amount']), float(amounts['other_manual_fee_amount']), float(amounts['other_fees']), float(amounts['tva_amount']), float(amounts['tva_add_amount']), float(amounts['net_amount']), notes,
        )
        with self.db.transaction():
            if mode == 'add':
                lid = int(self.db.exec(
                    "INSERT INTO partner_liquidations(company_id,partner_id,client_id,shipment_id,invoice_id,partner_ref,doc_date,currency_id,gross_sales,commercial_discount_rate,commission_rate,commission_amount,manual_fees,other_manual_fees,other_fees,tva_amount,tva_add_amount,net_amount,notes,created_at,updated_at,active) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                    vals + (nowts, nowts),
                ))
            else:
                lid = int(current['id'])
                self.db.exec(
                    "UPDATE partner_liquidations SET company_id=?,partner_id=?,client_id=?,shipment_id=?,invoice_id=?,partner_ref=?,doc_date=?,currency_id=?,gross_sales=?,commercial_discount_rate=?,commission_rate=?,commission_amount=?,manual_fees=?,other_manual_fees=?,other_fees=?,tva_amount=?,tva_add_amount=?,net_amount=?,notes=?,updated_at=? WHERE id=?",
                    vals + (nowts, lid),
                )
                previous_shipment_id = self._to_int(current.get('shipment_id'))
                if invoice_id and previous_shipment_id and previous_shipment_id != shipment_id:
                    # The linked invoice follows the liquidation to its new shipment.
                    self.db.exec(
                        "DELETE FROM invoice_shipment_links WHERE invoice_id=? AND shipment_id=? AND IFNULL(liquidation_id,?)=?",
                        (int(invoice_id), int(previous_shipment_id), lid, lid),
                    )
                    self.db.exec(
                        "UPDATE invoices SET shipment_id=? WHERE id=? AND shipment_id=?",
                        (shipment_id, int(invoice_id), int(previous_shipment_id)),
                    )
                    self.db.exec(
                        "UPDATE invoice_items SET shipment_id=? WHERE invoice_id=? AND shipment_id=?",
                        (shipment_id, int(invoice_id), int(previous_shipment_id)),
                    )
                self.db.exec("UPDATE partner_liquidation_sale_lines SET active=0 WHERE liquidation_id=?", (lid,))
                if fee_lines_payload is not None:
                    self.db.exec("UPDATE partner_liquidation_fee_lines SET active=0 WHERE liquidation_id=?", (lid,))
            for line in sale_lines_payload:
                raw_line_type = safe_str(line.get('line_type')).strip().upper()
                line_type = 'DEDUCTION' if raw_line_type in {'DEDUCTION', 'CREDIT', 'AVOIR'} else 'SALE'
                desc = safe_str(line.get('description')).strip()
                fc_name = safe_str(line.get('final_client_name')).strip()
                if is_split_shipment and client_id:
                    fc_id = int(client_id)
                else:
                    fc_id = self._to_int(line.get('final_client_id'))
                    if fc_name:
                        fc_id = self._reference_id('clients', 'name', fc_name, clients, fc_id)
                boxes = self._to_int(line.get('boxes')) or 0
                net_weight = self._to_float(line.get('net_weight')) or 0.0
                gross_weight = self._to_float(line.get('gross_weight')) or 0.0
                unit_price = self._to_float(line.get('unit_price')) or 0.0
                amount = self._to_float(line.get('amount'))
                if amount is None:
                    qty_ref = net_weight if net_weight > 0 else float(boxes)
                    amount = qty_ref * unit_price
                amount = -abs(float(amount or 0.0)) if line_type == 'DEDUCTION' else float(amount or 0.0)
                if not desc and boxes <= 0 and net_weight <= 0 and gross_weight <= 0 and unit_price <= 0 and abs(amount) <= 1e-9:
                    continue
                self.db.exec(
                    "INSERT INTO partner_liquidation_sale_lines(liquidation_id,line_type,final_client_id,description,boxes,net_weight,gross_weight,unit_price,amount,created_at,active) VALUES(?,?,?,?,?,?,?,?,?,?,1)",
                    (lid, line_type, fc_id, desc or None, int(boxes), float(net_weight), float(gross_weight), float(unit_price), float(amount), nowts),
                )
            fee_map = self.active_expense_category_map()
            for line in fee_lines_payload or []:
                cat_name = safe_str(line.get('category_label')).strip()
                cat_id = self._to_int(line.get('category_id'))
                if cat_name:
                    cat_id = self._reference_id('expense_categories', 'label', cat_name, fee_map, cat_id)
                desc = safe_str(line.get('description')).strip()
                amount = self._to_float(line.get('amount')) or 0.0
                if not desc and amount <= 0 and not cat_id:
                    continue
                self.db.exec(
                    "INSERT INTO partner_liquidation_fee_lines(liquidation_id,category_id,description,amount,created_at,active) VALUES(?,?,?,?,?,1)",
                    (lid, cat_id, desc or None, float(amount), nowts),
                )
        if shipment_id:
            self._run_derived('recompute_liquidation_for_shipment', self.db.recompute_liquidation_for_shipment, int(shipment_id))
            self.sync_linked_invoices_for_shipment(int(shipment_id))
        else:
            self._run_derived('recompute_liquidation', self.db.recompute_liquidation, int(lid))
            self._run_derived('sync_invoice_from_liquidation', self.sync_invoice_from_liquidation, int(lid))
        return lid

    def deactivate_liquidation(self, record_id: int) -> None:
        """Delete a liquidation; an invoiced one is refused.

        Debts are reported per liquidation: deleting it while its invoice stays
        active would hide what is still owed on that invoice.
        """
        lid = int(record_id)
        invoice_numbers = [
            safe_str(row['invoice_no']).strip() or f"#{int(row['id'])}"
            for row in self.db.q(
                """
                SELECT DISTINCT i.id, i.invoice_no
                  FROM v_liquidation_invoice_coverage vic
                  JOIN invoices i ON i.id=vic.invoice_id
                 WHERE vic.liquidation_id=? AND IFNULL(vic.advance_only,0)=0
                 ORDER BY i.id
                """,
                (lid,),
            )
        ]
        if invoice_numbers:
            raise ValueError(
                f"Suppression impossible : cette liquidation est déjà facturée ({', '.join(invoice_numbers)}). "
                "Supprimez d'abord la facture."
            )
        with self.db.transaction():
            self.db.exec("UPDATE partner_liquidations SET active=0, updated_at=? WHERE id=?", (now_iso(), lid))
            # Amounts already received stay on the shipment and will be found
            # again by the next liquidation created for it.
            for table in ('client_payment_allocations', 'invoice_advance_allocations'):
                self.db.exec(f"UPDATE {table} SET liquidation_id=NULL WHERE liquidation_id=? AND shipment_id IS NOT NULL", (lid,))

    @staticmethod
    def _not_invoiced_condition(include_invoice_id: int | None, params: list[Any]) -> str:
        """SQL filter: liquidation pl is not invoiced yet, or only by the given invoice."""
        invoiced = (
            "SELECT liquidation_id FROM v_liquidation_invoice_coverage "
            "WHERE liquidation_id IS NOT NULL AND IFNULL(advance_only,0)=0"
        )
        if not include_invoice_id:
            return f"pl.id NOT IN ({invoiced})"
        params.extend([int(include_invoice_id)] * 2)
        return f"(pl.invoice_id=? OR pl.id NOT IN ({invoiced} AND invoice_id<>?))"

    def liquidation_options_for_invoice(self, company_name: str = '', client_name: str = '', shipment_id: int | None = None, include_invoice_id: int | None = None) -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(pl.active,1)=1"]
        if company_name:
            where.append('co.name=?')
            params.append(company_name)
        if client_name:
            where.append("(IFNULL(cl.name,'')=? OR IFNULL(par.name,'')=?)")
            params.extend([client_name, client_name])
        if shipment_id:
            where.append('pl.shipment_id=?')
            params.append(int(shipment_id))
        where.append(self._not_invoiced_condition(include_invoice_id, params))
        rows = self.db.q(
            f"""
            SELECT pl.id, IFNULL(pl.doc_date,'') AS doc_date, IFNULL(pl.doc_date,'') AS sale_date, IFNULL(pl.partner_ref,'') AS partner_ref,
                   IFNULL(par.name,'') AS partner_name, IFNULL(cl.name,'') AS client_name, IFNULL(cu.code,'') AS currency_code,
                   IFNULL(s.trailer_no,'') AS trailer_no, ROUND(IFNULL(pl.net_amount,0),2) AS net_amount
              FROM partner_liquidations pl
              LEFT JOIN companies co ON co.id=pl.company_id
              LEFT JOIN clients par ON par.id=pl.partner_id
              LEFT JOIN clients cl ON cl.id=pl.client_id
              LEFT JOIN currencies cu ON cu.id=pl.currency_id
              LEFT JOIN shipments s ON s.id=pl.shipment_id
             WHERE {' AND '.join(where)}
             ORDER BY IFNULL(pl.doc_date,'' ) ASC, pl.id ASC
            """,
            tuple(params),
        )
        out = []
        for r in rows:
            parts = [safe_str(r['partner_ref']).strip(), safe_str(r['doc_date']).strip(), safe_str(r['trailer_no']).strip(), money(r['net_amount']) + (' ' + safe_str(r['currency_code']).strip() if safe_str(r['currency_code']).strip() else '')]
            label = ' | '.join(x for x in parts if x) or f"Liquidation #{int(r['id'])}"
            out.append({'id': int(r['id']), 'label': label, 'client_name': safe_str(r['client_name']), 'partner_name': safe_str(r['partner_name'])})
        return out

    def available_liquidations_for_invoice(self, company_name: str = '', client_name: str = '', shipment_id: int | None = None, include_invoice_id: int | None = None) -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ["IFNULL(pl.active,1)=1"]
        if company_name:
            where.append('co.name=?')
            params.append(company_name)
        if client_name:
            # The liquidation already linked to the edited invoice stays offered
            # even when that invoice was issued to another client.
            where.append("(IFNULL(cl.name,'')=? OR IFNULL(par.name,'')=? OR pl.invoice_id=?)")
            params.extend([client_name, client_name, int(include_invoice_id or 0)])
        if shipment_id:
            where.append('pl.shipment_id=?')
            params.append(int(shipment_id))
        where.append(self._not_invoiced_condition(include_invoice_id, params))
        rows = self.db.q(
            f"""
            SELECT pl.id, IFNULL(pl.doc_date,'') AS doc_date, IFNULL(pl.doc_date,'') AS sale_date, IFNULL(pl.partner_ref,'') AS partner_ref,
                   IFNULL(par.name,'') AS partner_name, IFNULL(cl.name,'') AS client_name, IFNULL(cu.code,'') AS currency_code,
                   IFNULL(s.trailer_no,'') AS trailer_no, ROUND(IFNULL(pl.net_amount,0),2) AS net_amount
              FROM partner_liquidations pl
              LEFT JOIN companies co ON co.id=pl.company_id
              LEFT JOIN clients par ON par.id=pl.partner_id
              LEFT JOIN clients cl ON cl.id=pl.client_id
              LEFT JOIN currencies cu ON cu.id=pl.currency_id
              LEFT JOIN shipments s ON s.id=pl.shipment_id
             WHERE {' AND '.join(where)}
             ORDER BY IFNULL(pl.doc_date,'' ) DESC, pl.id DESC
            """,
            tuple(params),
        )
        out = []
        for r in rows:
            parts = [safe_str(r['partner_ref']).strip(), safe_str(r['doc_date']).strip(), safe_str(r['trailer_no']).strip(), money(r['net_amount']) + (' ' + safe_str(r['currency_code']).strip() if safe_str(r['currency_code']).strip() else '')]
            label = ' | '.join(x for x in parts if x) or f"Liquidation #{int(r['id'])}"
            out.append({'id': int(r['id']), 'label': label, 'client_name': safe_str(r['client_name']), 'partner_name': safe_str(r['partner_name'])})
        return out

    def liquidation_invoice_payload(self, liquidation_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT pl.*, IFNULL(co.name,'') AS company_name, IFNULL(par.name,'') AS partner_name, IFNULL(cl.name,'') AS client_name,
                   IFNULL(cu.code,'') AS currency_code, IFNULL(s.trailer_no,'') AS trailer_no, IFNULL(s.export_no,'') AS export_no,
                   IFNULL(s.arrival_weight,0) AS arrival_weight
              FROM partner_liquidations pl
              LEFT JOIN companies co ON co.id=pl.company_id
              LEFT JOIN clients par ON par.id=pl.partner_id
              LEFT JOIN clients cl ON cl.id=pl.client_id
              LEFT JOIN currencies cu ON cu.id=pl.currency_id
              LEFT JOIN shipments s ON s.id=pl.shipment_id
             WHERE pl.id=?
            """,
            (int(liquidation_id),),
        )
        if not row:
            return None
        data = dict(row)
        data['sale_date'] = safe_str(data.get('doc_date')).strip()
        sums = self.db.one(
            "SELECT "
            "SUM(CASE WHEN UPPER(IFNULL(line_type,'SALE'))='DEDUCTION' THEN 0 ELSE IFNULL(net_weight,0) END) AS nw, "
            "SUM(CASE WHEN UPPER(IFNULL(line_type,'SALE'))='DEDUCTION' THEN 0 ELSE IFNULL(boxes,0) END) AS bx "
            "FROM partner_liquidation_sale_lines WHERE liquidation_id=? AND IFNULL(active,1)=1",
            (int(liquidation_id),),
        )
        nw = float(sums['nw'] or 0) if sums else 0.0
        bx = float(sums['bx'] or 0) if sums else 0.0
        split_info = self.shipment_split_remaining(data.get('shipment_id'))
        if split_info.get('multi_final_clients_enabled'):
            total_boxes = float(split_info.get('total_boxes') or 0.0)
            total_net_weight = float(split_info.get('total_net_weight') or 0.0)
            if bx > EPS_PAYMENT and total_boxes > EPS_PAYMENT and total_net_weight > EPS_PAYMENT:
                qty = round(total_net_weight * (bx / total_boxes), 3)
                unit = 'Kg'
            else:
                qty = nw if nw > EPS_PAYMENT else bx
                unit = 'Kg' if nw > EPS_PAYMENT else ('BOX' if bx > EPS_PAYMENT else '')
        else:
            ship_qty = self.db.get_shipment_invoice_qty(data.get('shipment_id'))
            qty = ship_qty if ship_qty > 0 else (nw if nw > 0 else bx)
            unit = 'Kg' if qty > 0 and (ship_qty > 0 or nw > 0) else ('BOX' if bx > 0 else '')
        if qty <= 0:
            qty = 0.0
        try:
            data.update(self.db.liquidation_financial_snapshot(int(liquidation_id)))
        except Exception:
            pass
        data['suggested_qty'] = qty
        data['suggested_unit'] = unit
        return data

    def grouped_liquidation_invoice_payload(self, liquidation_ids: list[int]) -> dict[str, Any] | None:
        ids = self._normalize_id_list(liquidation_ids)
        payloads: list[dict[str, Any]] = []
        for liquidation_id in ids:
            payload = self.liquidation_invoice_payload(int(liquidation_id))
            if payload:
                payloads.append(payload)
        if not payloads:
            return None

        def _trailer_key(value: Any) -> str:
            return re.sub(r'[\s\-]+', '', safe_str(value).strip().upper())

        shipment_ids = {int(p['shipment_id']) for p in payloads if self._to_int(p.get('shipment_id'))}
        trailer_keys = {_trailer_key(p.get('trailer_no')) for p in payloads if safe_str(p.get('trailer_no')).strip()}
        company_names = {safe_str(p.get('company_name')).strip() for p in payloads if safe_str(p.get('company_name')).strip()}
        currency_codes = {safe_str(p.get('currency_code')).strip() for p in payloads if safe_str(p.get('currency_code')).strip()}
        partner_names = {safe_str(p.get('partner_name')).strip() for p in payloads if safe_str(p.get('partner_name')).strip()}
        if len(company_names) > 1:
            raise ValueError("Les liquidations sélectionnées n'appartiennent pas à la même société.")
        if len(currency_codes) > 1:
            raise ValueError("Les liquidations sélectionnées n'utilisent pas la même devise.")
        if len(trailer_keys) > 1:
            raise ValueError("Vous ne pouvez regrouper que des liquidations de la même remorque.")
        if len(shipment_ids) > 1:
            raise ValueError("Vous ne pouvez regrouper que des liquidations liées à la même expédition.")
        if len(partner_names) > 1:
            raise ValueError("Les liquidations sélectionnées ne concernent pas le même partenaire.")

        first = dict(payloads[0])
        client_names = _sorted_unique_strings([p.get('client_name') for p in payloads])
        partner_refs = _sorted_unique_strings([p.get('partner_ref') for p in payloads])
        qty_rows: list[tuple[float, str]] = [
            (float(p.get('suggested_qty') or 0.0), safe_str(p.get('suggested_unit')).strip())
            for p in payloads
        ]
        units = [unit for _qty, unit in qty_rows if unit]
        first.update({
            'liquidation_ids': ids,
            'liquidation_count': len(payloads),
            'client_names': client_names,
            'partner_refs': partner_refs,
            'net_amount': round(sum(float(p.get('net_amount') or 0.0) for p in payloads), 2),
            'suggested_qty': round(sum(float(qty or 0.0) for qty, _unit in qty_rows), 3),
            'suggested_unit': units[0] if units else 'Kg',
            'client_name': client_names[0] if len(client_names) == 1 else '',
            'partner_ref': ' / '.join(partner_refs),
        })
        return first

    # Debt reporting follows the same liquidation-level rule: use liquidation_id as
    # the reporting grain and keep trailer/remorque as a display field only.
    def _debt_records_liquidation_coverage(self, search: str = '', company: str = 'Toutes', client: str = 'Tous', kind: str = 'all') -> list[dict[str, Any]]:
        company_id = self.active_company_map().get(company) if company and not _is_all_token(company) else None
        search = (search or '').strip()
        params: list[Any] = []
        where = ["IFNULL(pl.active,1)=1"]
        if company_id:
            where.append("pl.company_id=?")
            params.append(int(company_id))
        client_cond = ''
        if client and not _is_all_token(client):
            client_cond = " AND IFNULL(client,'')=?"
            params.append(client)
        if kind == 'invoice':
            kind_cond = " AND (IFNULL(invoice_total,0) > 0.000001 OR IFNULL(advance_allocated,0) > 0.000001)"
        elif kind == 'shipment':
            kind_cond = " AND IFNULL(invoice_total,0) <= 0.000001 AND IFNULL(advance_allocated,0) <= 0.000001"
        else:
            kind_cond = ''
        search_cond = ''
        if search:
            like = f"%{search}%"
            search_cond = " AND (IFNULL(client,'') LIKE ? OR IFNULL(remorque,'') LIKE ? OR IFNULL(export_no,'') LIKE ? OR IFNULL(camion,'') LIKE ? OR IFNULL(invoice_no,'') LIKE ?)"
            params.extend([like, like, like, like, like])
        rows = self.db.q(
            f"""
            WITH liq_base AS (
                SELECT pl.id AS liquidation_id,
                       pl.shipment_id,
                       IFNULL(co.name,'') AS company,
                       CASE
                           WHEN LOWER(IFNULL(s.sale_mode,'')) LIKE 'con%' AND IFNULL(par.name,'')<>'' THEN IFNULL(par.name,'')
                           WHEN LOWER(IFNULL(s.sale_mode,'')) LIKE 'con%' AND IFNULL(ship_par.name,'')<>'' THEN IFNULL(ship_par.name,'')
                           ELSE COALESCE(NULLIF(IFNULL(cl.name,''),''), NULLIF(IFNULL(ship_cl.name,''),''), NULLIF(IFNULL(par.name,''),''), NULLIF(IFNULL(ship_par.name,''),''), '-')
                       END AS client,
                       COALESCE(NULLIF(IFNULL(pl.doc_date,''),''), IFNULL(s.date,'')) AS date,
                       IFNULL(s.export_no,'') AS export_no,
                       IFNULL(s.trailer_no,'') AS remorque,
                       IFNULL(s.truck_no,'') AS camion,
                       IFNULL(cu.code,'') AS currency,
                       ROUND(IFNULL(pl.net_amount,0),2) AS net_liquidation
                  FROM partner_liquidations pl
                  LEFT JOIN shipments s ON s.id=pl.shipment_id
                  LEFT JOIN companies co ON co.id=pl.company_id
                  LEFT JOIN clients cl ON cl.id=pl.client_id
                  LEFT JOIN clients par ON par.id=pl.partner_id
                  LEFT JOIN clients ship_cl ON ship_cl.id=s.client_id
                  LEFT JOIN clients ship_par ON ship_par.id=s.partner_id
                  LEFT JOIN currencies cu ON cu.id=pl.currency_id
                 WHERE {' AND '.join(where)}
            ),
            invoice_candidates AS (
                SELECT vic.liquidation_id,
                       vic.invoice_id,
                       vic.source_priority,
                       MIN(vic.source_priority) OVER (PARTITION BY vic.liquidation_id) AS best_source_priority,
                       ROUND(IFNULL(pl.net_amount,0),2) AS basis,
                       SUM(ROUND(IFNULL(pl.net_amount,0),2)) OVER (PARTITION BY vic.invoice_id) AS basis_total,
                       COUNT(*) OVER (PARTITION BY vic.invoice_id) AS liquidation_count
                  FROM v_liquidation_invoice_coverage vic
                  JOIN partner_liquidations pl ON pl.id=vic.liquidation_id
                 WHERE IFNULL(pl.active,1)=1
                   AND IFNULL(vic.advance_only,0)=0
            ),
            -- As in liquidation_records: the invoice of the liquidation itself comes before those that
            -- are only linked to its shipment, otherwise the same debt is counted twice.
            invoice_basis AS (
                SELECT liquidation_id, invoice_id, basis, basis_total, liquidation_count
                  FROM invoice_candidates
                 WHERE source_priority=best_source_priority
            ),
            invoice_rollup AS (
                SELECT ib.liquidation_id,
                       ROUND(SUM(
                           CASE
                               WHEN IFNULL(ib.basis_total,0) > 0 THEN IFNULL(i.total_ttc,0) * IFNULL(ib.basis,0) / ib.basis_total
                               WHEN IFNULL(ib.liquidation_count,0) > 0 THEN IFNULL(i.total_ttc,0) / ib.liquidation_count
                               ELSE IFNULL(i.total_ttc,0)
                           END
                       ), 2) AS invoice_total,
                       REPLACE(GROUP_CONCAT(DISTINCT NULLIF(TRIM(IFNULL(i.invoice_no,'')),'')), ',', ' | ') AS invoice_refs
                  FROM invoice_basis ib
                  JOIN invoices i ON i.id=ib.invoice_id
                 GROUP BY ib.liquidation_id
            ),
            advance_rollup AS (
                SELECT vac.liquidation_id,
                       ROUND(SUM(IFNULL(vac.allocated_amount,0)),2) AS advance_allocated,
                       REPLACE(GROUP_CONCAT(DISTINCT NULLIF(TRIM(IFNULL(ai.invoice_no,'')),'')), ',', ' | ') AS advance_invoice_refs
                  FROM v_liquidation_advance_coverage vac
                  LEFT JOIN invoices ai ON ai.id=vac.advance_invoice_id
                 GROUP BY vac.liquidation_id
            ),
            payment_rollup AS (
                SELECT vpc.liquidation_id,
                       ROUND(SUM(IFNULL(vpc.covered_amount,0)),2) AS payment_covered
                  FROM v_liquidation_payment_coverage vpc
                 GROUP BY vpc.liquidation_id
            ),
            review_rollup AS (
                SELECT liquidation_id,
                       COUNT(DISTINCT source_table || ':' || source_id) AS manual_review_count,
                       REPLACE(GROUP_CONCAT(DISTINCT review_reason), ',', ' | ') AS manual_review_reasons
                  FROM v_liquidation_manual_review
                 GROUP BY liquidation_id
            ),
            calc AS (
                SELECT lb.company,
                       lb.client,
                       lb.date,
                       lb.export_no,
                       lb.remorque,
                       lb.camion,
                       lb.currency,
                       lb.net_liquidation,
                       COALESCE(NULLIF(IFNULL(ir.invoice_refs,''),''), NULLIF(IFNULL(ar.advance_invoice_refs,''),''), '') AS invoice_no,
                       ROUND(IFNULL(ir.invoice_total,0),2) AS invoice_total,
                       ROUND(IFNULL(ar.advance_allocated,0),2) AS advance_allocated,
                       ROUND(IFNULL(pr.payment_covered,0),2) AS payment_covered,
                       IFNULL(rr.manual_review_count,0) AS manual_review_count,
                       IFNULL(rr.manual_review_reasons,'') AS manual_review_reasons,
                       lb.shipment_id,
                       lb.liquidation_id
                  FROM liq_base lb
                  LEFT JOIN invoice_rollup ir ON ir.liquidation_id=lb.liquidation_id
                  LEFT JOIN advance_rollup ar ON ar.liquidation_id=lb.liquidation_id
                  LEFT JOIN payment_rollup pr ON pr.liquidation_id=lb.liquidation_id
                  LEFT JOIN review_rollup rr ON rr.liquidation_id=lb.liquidation_id
            ),
            final_rows AS (
                SELECT company,
                       client,
                       date,
                       export_no,
                       remorque,
                       camion,
                       currency,
                       net_liquidation,
                       invoice_no,
                       invoice_total,
                       advance_allocated,
                       payment_covered,
                       ROUND(IFNULL(payment_covered,0),2) AS paid,
                       ROUND(
                           CASE
                               WHEN IFNULL(invoice_total,0) > 0.000001 THEN IFNULL(invoice_total,0)
                               ELSE IFNULL(net_liquidation,0)
                           END,
                           2
                       ) AS target_total,
                       shipment_id,
                       liquidation_id,
                       manual_review_count,
                       manual_review_reasons
                  FROM calc
            )
            SELECT company,
                   client,
                   date,
                   export_no,
                   remorque,
                   currency,
                   net_liquidation,
                   invoice_no,
                   invoice_total,
                   paid,
                   payment_covered,
                   advance_allocated,
                   ROUND(
                       CASE
                           WHEN (IFNULL(target_total,0) - IFNULL(paid,0)) < 0 THEN 0
                           WHEN IFNULL(paid,0) > 0.000001 AND (IFNULL(target_total,0) - IFNULL(paid,0)) <= 3.0 THEN 0
                           ELSE (IFNULL(target_total,0) - IFNULL(paid,0))
                       END,
                       2
                   ) AS due,
                   CASE
                        WHEN IFNULL(manual_review_count,0) > 0 THEN 'À vérifier'
                        WHEN IFNULL(invoice_total,0) <= 0.000001 AND IFNULL(advance_allocated,0) <= 0.000001 AND IFNULL(net_liquidation,0) <= 0.000001 THEN 'Sans liquidation'
                        WHEN IFNULL(invoice_total,0) <= 0.000001 AND IFNULL(advance_allocated,0) <= 0.000001 THEN 'Liquidation non facturée'
                        WHEN (IFNULL(target_total,0) - IFNULL(paid,0)) <= 0.000001 THEN 'Soldée'
                        WHEN IFNULL(paid,0) > 0.000001 AND (IFNULL(target_total,0) - IFNULL(paid,0)) <= 3.0 THEN 'Soldée'
                        ELSE 'Ouverte'
                    END AS statut,
                    shipment_id,
                    liquidation_id,
                    manual_review_count,
                    manual_review_reasons
              FROM final_rows
             WHERE 1=1{client_cond}{kind_cond}{search_cond}
             ORDER BY date ASC, liquidation_id ASC
            """,
            tuple(params),
        )
        return [dict(r) for r in rows]

    def debt_records(self, search: str = '', company: str = 'Toutes', client: str = 'Tous', kind: str = 'all') -> list[dict[str, Any]]:
        return self._debt_records_liquidation_coverage(search=search, company=company, client=client, kind=kind)

    def carrier_debt_records(self, search: str = '', company: str = 'Toutes') -> list[dict[str, Any]]:
        company_id = None
        if company and not _is_all_token(company):
            company_id = self.active_company_map().get(company)
        rows = self.db.carrier_debts_rows(company_id=company_id, search_text=search)
        return [dict(r) for r in rows]

    def attachment_count(self, entity_type: str, entity_id: int) -> int:
        row = self.db.one(
            "SELECT COUNT(*) AS c FROM attachments WHERE entity_type=? AND entity_id=? AND IFNULL(active,1)=1",
            (entity_type, int(entity_id)),
        )
        return int(row['c']) if row else 0

    def attachment_records(self, entity_type: str, entity_id: int) -> list[dict[str, Any]]:
        return [
            {
                'id': int(r[0]),
                'doc_type': _normalized_attachment_doc_type(entity_type, r[1]),
                'filename': safe_str(r[2]),
                'path': safe_str(r[3]),
                'created_at': safe_str(r[4]),
            }
            for r in self.db.list_attachments(entity_type, int(entity_id))
        ]

    # A customs file belongs to its shipment. Old ones without a shipment are found by trailer and
    # company; the trailer alone is not enough, because several shipments use the same one.
    _CUSTOMS_OF_SHIPMENT = """IFNULL(cc.active,1)=1
        AND (cc.shipment_id=s.id
             OR (cc.shipment_id IS NULL AND TRIM(IFNULL(s.trailer_no,''))<>''
                 AND TRIM(IFNULL(cc.trailer_no,''))=TRIM(s.trailer_no) AND IFNULL(cc.company_id,0)=IFNULL(s.company_id,0)))"""

    def customs_ids_for_shipment(self, shipment_id: int) -> list[int]:
        rows = self.db.q(
            f"SELECT cc.id FROM shipments s JOIN customs_clearances cc ON {self._CUSTOMS_OF_SHIPMENT} WHERE s.id=? ORDER BY IFNULL(cc.date,''), cc.id",
            (int(shipment_id),),
        )
        return [int(row['id']) for row in rows]

    def merge_candidates(self) -> list[dict[str, Any]]:
        """The rows of the merged export: every shipment, then the advance invoices that have none yet."""
        shipments = self.db.q(
            f"""
            WITH invoice_links AS (
                SELECT shipment_id, id AS invoice_id, IFNULL(invoice_no,'') AS invoice_no
                  FROM invoices WHERE IFNULL(active,1)=1 AND shipment_id IS NOT NULL
                UNION
                SELECT l.shipment_id, i.id, IFNULL(i.invoice_no,'')
                  FROM invoice_shipment_links l JOIN invoices i ON i.id=l.invoice_id
                 WHERE IFNULL(l.active,1)=1 AND IFNULL(i.active,1)=1
            ),
            payment_links AS (
                SELECT il.shipment_id, p.id AS payment_id
                  FROM invoice_links il JOIN payments p ON p.invoice_id=il.invoice_id
                UNION
                SELECT il.shipment_id, a.payment_id
                  FROM invoice_links il JOIN client_payment_allocations a ON a.invoice_id=il.invoice_id AND IFNULL(a.active,1)=1
                UNION
                SELECT shipment_id, payment_id
                  FROM client_payment_allocations WHERE shipment_id IS NOT NULL AND IFNULL(active,1)=1
            ),
            files AS (
                SELECT entity_type, entity_id, COUNT(*) AS files FROM attachments WHERE IFNULL(active,1)=1 GROUP BY entity_type, entity_id
            ),
            payment_files AS (
                SELECT pl.shipment_id, SUM(f.files) AS files
                  FROM payment_links pl JOIN payments p ON p.id=pl.payment_id AND IFNULL(p.active,1)=1
                  JOIN files f ON f.entity_type='payment' AND f.entity_id=pl.payment_id
                 GROUP BY pl.shipment_id
            ),
            customs_files AS (
                SELECT s.id AS shipment_id, SUM(f.files) AS files
                  FROM shipments s JOIN customs_clearances cc ON {self._CUSTOMS_OF_SHIPMENT}
                  JOIN files f ON f.entity_type='customs_clearance' AND f.entity_id=cc.id
                 GROUP BY s.id
            )
            SELECT 'shipment' AS kind, s.id, TRIM(s.trailer_no) AS trailer_no, IFNULL(co.name,'') AS company,
                   COALESCE(NULLIF(TRIM(partner.name),''), client.name, '') AS party_name,
                   IFNULL((SELECT GROUP_CONCAT(DISTINCT NULLIF(TRIM(invoice_no),'')) FROM invoice_links WHERE shipment_id=s.id),'') AS invoice_no,
                   (SELECT COUNT(*) FROM partner_liquidations WHERE shipment_id=s.id AND IFNULL(active,1)=1) AS liquidation_count,
                   IFNULL(cf.files,0) AS customs_attachment_count, IFNULL(pf.files,0) AS payment_attachment_count,
                   IFNULL(sf.files,0) AS shipment_attachment_count
              FROM shipments s
              LEFT JOIN companies co ON co.id=s.company_id
              LEFT JOIN clients client ON client.id=s.client_id
              LEFT JOIN clients partner ON partner.id=s.partner_id
              LEFT JOIN customs_files cf ON cf.shipment_id=s.id
              LEFT JOIN payment_files pf ON pf.shipment_id=s.id
              LEFT JOIN files sf ON sf.entity_type='shipment' AND sf.entity_id=s.id
             WHERE IFNULL(s.active,1)=1 AND TRIM(IFNULL(s.trailer_no,''))<>''
            """
        )
        advances = self.db.q(
            """
            SELECT 'invoice' AS kind, i.id, '' AS trailer_no, IFNULL(co.name,'') AS company,
                   CASE WHEN i.invoice_recipient_mode='partner' AND TRIM(IFNULL(recipient.name,''))<>''
                        THEN recipient.name ELSE IFNULL(client.name,'') END AS party_name,
                   IFNULL(i.invoice_no,'') AS invoice_no, 0 AS liquidation_count, 0 AS customs_attachment_count,
                   (SELECT COUNT(*) FROM attachments a JOIN payments p ON p.id=a.entity_id AND IFNULL(p.active,1)=1
                     WHERE a.entity_type='payment' AND IFNULL(a.active,1)=1
                       AND (p.invoice_id=i.id OR p.id IN (SELECT payment_id FROM client_payment_allocations
                                                           WHERE invoice_id=i.id AND IFNULL(active,1)=1))) AS payment_attachment_count,
                   0 AS shipment_attachment_count
              FROM invoices i
              LEFT JOIN companies co ON co.id=i.company_id
              LEFT JOIN clients client ON client.id=i.client_id
              LEFT JOIN clients recipient ON recipient.id=i.invoice_recipient_id
             WHERE IFNULL(i.active,1)=1 AND IFNULL(i.shipment_id,0)=0
               AND NOT EXISTS (SELECT 1 FROM invoice_shipment_links l WHERE l.invoice_id=i.id AND IFNULL(l.active,1)=1)
               AND EXISTS (SELECT 1 FROM invoice_items it
                            WHERE it.invoice_id=i.id AND IFNULL(it.active,1)=1
                              AND (LOWER(TRIM(IFNULL(it.qty_display,''))) IN ('ff','forfait','forfaitaire')
                                   OR LOWER(TRIM(IFNULL(it.description,''))) LIKE 'avance sur vente%'))
            """
        )
        doc_types: dict[int, set[str]] = {}
        for row in self.db.q("SELECT DISTINCT entity_id, doc_type FROM attachments WHERE entity_type='shipment' AND IFNULL(active,1)=1"):
            doc_types.setdefault(int(row['entity_id']), set()).add(_normalized_attachment_doc_type('shipment', row['doc_type']))
        records = [
            {**dict(row), 'doc_types': doc_types.get(int(row['id']), set()) if row['kind'] == 'shipment' else set()}
            for row in (*shipments, *advances)
        ]
        order = ('trailer_no', 'invoice_no', 'company', 'party_name')
        records.sort(key=lambda record: (record['kind'] == 'invoice', *(_natural_sort_key(record[key]) for key in order)))
        return records

    def add_attachment_file(self, entity_type: str, entity_id: int, file_path: str, doc_type: str = 'GENERIC') -> int:
        return int(self.db.archive_attachment_file(entity_type, int(entity_id), file_path, doc_type=str(doc_type or 'GENERIC')))

    def delete_attachment_record(self, attach_id: int) -> None:
        self.db.delete_attachment(int(attach_id))

    # ------------------------------------------------------------------
    # Shipment CRUD
    # ------------------------------------------------------------------
    def shipment_form_options(self) -> dict[str, list[str]]:
        final_clients = self.client_names()
        return {
            'companies': self.company_names(),
            'clients': self.client_names(),
            'final_clients': final_clients,
            'partners': self.partner_names(),
            'transporters': self.transporter_names(),
            'cities': self.city_names(),
            'statuses': self.shipment_status_labels(),
            'currencies': self.currency_codes(),
            'brands': self.brand_labels(),
            'merchandise_types': self.merchandise_type_labels(),
            'package_types': self.unit_codes(),
            'sale_modes': ['Non défini', 'Consignation', 'Directe'],
        }

    def _ensure_transporter_exists(self, name: Any) -> int | None:
        nm = safe_str(name).strip()
        if not nm:
            return None
        row = self.db.one("SELECT id FROM transporters WHERE name=?", (nm,))
        if row:
            self.db.exec("UPDATE transporters SET active=1 WHERE id=?", (int(row['id']),))
            return int(row['id'])
        try:
            self.db.exec("INSERT INTO transporters(name, created_at, active) VALUES(?,?,1)", (nm, now_iso()))
        except Exception:
            self.db.exec("INSERT INTO transporters(name, active) VALUES(?,1)", (nm,))
        row = self.db.one("SELECT id FROM transporters WHERE name=?", (nm,))
        return int(row['id']) if row else None

    def shipment_record_by_id(self, shipment_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT s.*, IFNULL(co.name,'') AS company_name,
                   IFNULL(cli.name,'') AS client_name,
                   IFNULL(par.name,'') AS partner_name,
                   IFNULL(t.name,'') AS transporter_name,
                   IFNULL(ss.label,'') AS status_label,
                   IFNULL(b.label,'') AS brand_label,
                   IFNULL(cur.code,'') AS currency_code
            FROM shipments s
            LEFT JOIN companies co ON co.id=s.company_id
            LEFT JOIN clients cli ON cli.id=s.client_id
            LEFT JOIN clients par ON par.id=s.partner_id
            LEFT JOIN transporters t ON t.id=s.transporter_id
            LEFT JOIN shipment_statuses ss ON ss.id=s.status_id
            LEFT JOIN brands b ON b.id=s.brand_id
            LEFT JOIN currencies cur ON cur.id=s.currency_id
            WHERE s.id=?
            """,
            (int(shipment_id),),
        )
        if not row:
            return None
        data = dict(row)
        data['dest_kind'], data['dest_name'] = self._shipment_destination(data)
        final_clients = self.shipment_final_client_records(int(shipment_id))
        data['final_client_ids'] = [int(item['id']) for item in final_clients]
        data['final_client_names'] = [safe_str(item['name']).strip() for item in final_clients]
        return data

    def _shipment_destination(self, row: dict[str, Any]) -> tuple[str, str]:
        """Destination of a stored shipment: ('PARTNER' or 'CLIENT', name).

        Older databases repeat a direct client in partner_id: the shipment goes
        to a partner only when that record really is one.
        """
        partner_id = self._to_int(row.get('partner_id'))
        client_id = self._to_int(row.get('client_id'))
        if partner_id:
            partner = self.db.one(
                "SELECT name FROM clients WHERE id=? AND (IFNULL(is_partner,0)=1 OR LOWER(IFNULL(role,''))='partner')",
                (int(partner_id),),
            )
            if partner:
                return 'PARTNER', safe_str(partner['name']).strip()
        dest_id = client_id or partner_id
        if not dest_id:
            return '', ''
        return 'CLIENT', safe_str(self.db.val("SELECT name FROM clients WHERE id=?", (int(dest_id),))).strip()

    def save_shipment(self, payload: dict[str, Any], mode: str = 'add', shipment_id: int | None = None) -> int:
        # Atomic: shipment row, extra columns and final-client rows are one
        # unit. Recalculations at the end go through _run_derived().
        with self.db.transaction():
            return self._save_shipment_impl(payload, mode, shipment_id)

    def _save_shipment_impl(self, payload: dict[str, Any], mode: str = 'add', shipment_id: int | None = None) -> int:
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row('shipments', shipment_id, 'Expédition introuvable ou supprimée.')
        company_id = self._reference_id('companies', 'name', payload.get('company_name'), self.active_company_map(), current.get('company_id'))
        if not company_id:
            raise ValueError("Expéditeur (Société) obligatoire.")

        export_no = safe_str(payload.get('export_no')).strip()
        if mode == 'add' and not export_no:
            raise ValueError("Le numéro d'expédition export est obligatoire.")
        if export_no:
            row = self.db.one("SELECT id FROM shipments WHERE export_no=? AND IFNULL(active,1)=1", (export_no,))
            if row and (mode == 'add' or int(row['id']) != int(shipment_id or 0)):
                raise ValueError("Ce numéro d'expédition existe déjà.")

        is_partner_dest = safe_str(payload.get('dest_kind')).strip().upper() in ('PARTNER', 'PARTENAIRE')
        dest_name = safe_str(payload.get('dest_name')).strip()
        client_id = None
        partner_id = None
        if dest_name:
            if current and ('PARTNER' if is_partner_dest else 'CLIENT', dest_name) == self._shipment_destination(current):
                client_id = self._to_int(current.get('client_id'))
                partner_id = self._to_int(current.get('partner_id'))
            elif is_partner_dest:
                partner_id = self.active_clients_map(True).get(dest_name)
            else:
                client_id = self.active_clients_map(False).get(dest_name)
            if not client_id and not partner_id:
                raise ValueError(f"Destinataire introuvable parmi les {'partenaires' if is_partner_dest else 'clients'} : {dest_name}")

        sale_mode_value = safe_str(payload.get('sale_mode')).strip() or 'Non d\u00e9fini'
        normalized_sale_mode = sale_mode_value.lower()
        multi_final_clients_enabled = bool(payload.get('multi_final_clients_enabled'))
        final_client_map = self.active_clients_map(False)
        for item in self.shipment_final_client_records(current.get('id')):
            final_client_map.setdefault(item['name'], item['id'])
        final_client_ids: list[int] = []
        for raw_name in payload.get('final_client_names') or []:
            final_name = safe_str(raw_name).strip()
            if not final_name:
                continue
            final_client_id = final_client_map.get(final_name)
            if not final_client_id:
                raise ValueError(f"Client final introuvable : {final_name}")
            if int(final_client_id) not in final_client_ids:
                final_client_ids.append(int(final_client_id))

        raw_partner_ref = payload.get('partner_ref', None)
        partner_ref = safe_str(current.get('partner_ref') if raw_partner_ref is None else raw_partner_ref).strip()
        dest_id = partner_id or client_id
        if partner_ref and dest_id:
            if mode != 'add' and shipment_id:
                row = self.db.one(
                    """SELECT id FROM shipments
                           WHERE IFNULL(active,1)=1 AND COALESCE(partner_id, client_id)=? AND partner_ref=? AND id<>?""",
                    (int(dest_id), partner_ref, int(shipment_id)),
                )
            else:
                row = self.db.one(
                    """SELECT id FROM shipments
                           WHERE IFNULL(active,1)=1 AND COALESCE(partner_id, client_id)=? AND partner_ref=?""",
                    (int(dest_id), partner_ref),
                )
            if row:
                raise ValueError("Cette référence partenaire existe déjà pour ce destinataire.")

        if 'transporter_name' in payload:
            transporter_id = self._ensure_transporter_exists(payload.get('transporter_name'))
        else:
            transporter_id = current.get('transporter_id')
        status_id = self._reference_id('shipment_statuses', 'label', payload.get('status_label'), self.active_status_map(), current.get('status_id'))
        brand_id = self._reference_id('brands', 'label', payload.get('brand_label'), self.active_brand_map(), current.get('brand_id'))
        currency_id = self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))

        gross_weight = self._typed_number(payload.get('gross_weight'), 'Poids brut') or 0.0
        arrival_weight = self._typed_number(payload.get('arrival_weight'), 'Poids net')
        box_count = int(self._typed_number(payload.get('box_count'), 'Nombre de colis', 0) or 0)
        unit_price = self._typed_number(payload.get('unit_price'), 'Prix unitaire', 4)
        if min(gross_weight, arrival_weight or 0.0, box_count, unit_price or 0.0) < 0:
            raise ValueError('Les poids, le nombre de colis et le prix ne peuvent pas être négatifs.')
        nowts = now_iso()
        date_val = safe_str(payload.get('date')).strip() or today_ymd()
        trailer_no = safe_str(payload.get('trailer_no')).strip() or None
        plomb = safe_str(payload.get('plomb')).strip() or None
        twin = self.db.one(
            """SELECT id FROM shipments
                WHERE IFNULL(active,1)=1 AND company_id=? AND date=? AND trailer_no=? AND plomb=? AND id<>?""",
            (int(company_id), date_val, trailer_no, plomb, int(current.get('id') or 0)),
        )
        if twin:
            raise ValueError("Une expédition existe déjà avec la même société, la même date, la même remorque et le même plomb.")

        if multi_final_clients_enabled:
            if not is_partner_dest or not normalized_sale_mode.startswith('con'):
                raise ValueError("L'option \"Plusieurs clients finaux\" exige une exp\u00e9dition en consignation vers un partenaire.")
            if len(final_client_ids) < 2:
                raise ValueError("S\u00e9lectionnez au moins deux clients finaux.")
            if box_count <= 0 and float(arrival_weight or 0.0) <= EPS_PAYMENT:
                raise ValueError("Renseignez le poids net ou le nombre de colis avant d'activer plusieurs clients finaux.")
        else:
            final_client_ids = []

        sid = int(shipment_id or 0) if shipment_id else 0
        if mode != 'add' and sid:
            current_multi = bool(int(self.db.val("SELECT IFNULL(multi_final_clients_enabled,0) FROM shipments WHERE id=?", (sid,)) or 0))
            if current_multi and not multi_final_clients_enabled:
                active_liquidations = int(self.db.val("SELECT COUNT(*) FROM partner_liquidations WHERE shipment_id=? AND IFNULL(active,1)=1", (sid,)) or 0)
                if active_liquidations > 0:
                    raise ValueError("Impossible de d\u00e9sactiver plusieurs clients finaux apr\u00e8s le d\u00e9but des liquidations.")
            if multi_final_clients_enabled:
                used_client_ids = {
                    int(row['client_id'])
                    for row in self.db.q(
                        "SELECT DISTINCT client_id FROM partner_liquidations WHERE shipment_id=? AND IFNULL(active,1)=1 AND client_id IS NOT NULL",
                        (sid,),
                    )
                    if self._to_int(row['client_id'])
                }
                if not used_client_ids.issubset(set(final_client_ids)):
                    raise ValueError("Certains clients finaux d\u00e9j\u00e0 utilis\u00e9s par des liquidations ne figurent plus dans la s\u00e9lection.")

        base_values = (
            partner_ref or None,
            export_no or None,
            company_id,
            client_id,
            partner_id,
            1 if multi_final_clients_enabled else 0,
            sale_mode_value or None,
            date_val,
            transporter_id,
            safe_str(payload.get('truck_no')).strip() or None,
            trailer_no,
            plomb,
            safe_str(payload.get('driver_name')).strip() or None,
            safe_str(payload.get('destination_text')).strip() or None,
            safe_str(payload.get('commodity')).strip() or None,
            safe_str(payload.get('package_type')).strip() or None,
            gross_weight,
            box_count,
            status_id,
            brand_id,
            arrival_weight,
        )

        if mode == 'add':
            sid = self.db.exec(
                """
                INSERT INTO shipments(
                    partner_ref, export_no, company_id, client_id, partner_id, multi_final_clients_enabled, sale_mode, date,
                    transporter_id, truck_no, trailer_no, plomb, driver_name, destination_text,
                    commodity, package_type, gross_weight, box_count, status_id, brand_id, arrival_weight,
                    created_at, updated_at, active
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)
                """,
                base_values + (nowts, nowts),
            )
        else:
            sid = int(current['id'])
            self.db.exec(
                """
                UPDATE shipments
                   SET partner_ref=?, export_no=?, company_id=?, client_id=?, partner_id=?, multi_final_clients_enabled=?, sale_mode=?, date=?,
                       transporter_id=?, truck_no=?, trailer_no=?, plomb=?, driver_name=?, destination_text=?,
                       commodity=?, package_type=?, gross_weight=?, box_count=?, status_id=?, brand_id=?, arrival_weight=?,
                       updated_at=?
                 WHERE id=?
                """,
                base_values + (nowts, sid),
            )

        self.db.exec(
            """
            UPDATE shipments
               SET unit_price=?, currency_id=?, objet=?, variety=?, notes=?, driver_phone=?,
                   driver2_enabled=?, driver2_name=?, driver2_phone=?, updated_at=?
             WHERE id=?
            """,
            (
                unit_price,
                currency_id,
                safe_str(payload.get('objet', current.get('objet'))).strip() or None,
                safe_str(payload.get('variety', current.get('variety'))).strip() or None,
                safe_str(payload.get('notes')).strip() or None,
                safe_str(payload.get('driver_phone')).strip() or None,
                1 if payload.get('driver2_enabled') else 0,
                safe_str(payload.get('driver2_name')).strip() or None,
                safe_str(payload.get('driver2_phone')).strip() or None,
                nowts,
                sid,
            ),
        )

        self.db.exec("UPDATE shipment_final_clients SET active=0 WHERE shipment_id=?", (int(sid),))
        for final_client_id in final_client_ids:
            self.db.exec(
                "INSERT INTO shipment_final_clients(shipment_id, client_id, created_at, active) VALUES(?,?,?,1)",
                (int(sid), int(final_client_id), nowts),
            )

        self._refresh_after_shipment_change(int(sid))
        return int(sid)

    def _refresh_after_shipment_change(self, shipment_id: int) -> None:
        self._run_derived('upsert_debt_from_shipment', self.db.upsert_debt_from_shipment, int(shipment_id))
        self._run_derived('upsert_carrier_debt_from_shipment', self.db.upsert_carrier_debt_from_shipment, int(shipment_id))
        self._run_derived('recompute_liquidation_for_shipment', self.db.recompute_liquidation_for_shipment, int(shipment_id))
        self.sync_linked_invoices_for_shipment(int(shipment_id))

    def deactivate_shipment(self, shipment_id: int) -> None:
        """Delete a shipment that no other active document refers to."""
        sid = int(shipment_id)
        self._refuse_if_used('cette expédition', [
            ('liquidations', self.db.val("SELECT COUNT(*) FROM partner_liquidations WHERE shipment_id=? AND IFNULL(active,1)=1", (sid,))),
            ('factures', self.db.val(
                """
                SELECT COUNT(*) FROM invoices i
                 WHERE IFNULL(i.active,1)=1
                   AND (i.shipment_id=? OR EXISTS (
                           SELECT 1 FROM invoice_shipment_links isl
                            WHERE isl.invoice_id=i.id AND isl.shipment_id=? AND IFNULL(isl.active,1)=1))
                """,
                (sid, sid),
            )),
            ('dédouanements', self.db.val("SELECT COUNT(*) FROM customs_clearances WHERE shipment_id=? AND IFNULL(active,1)=1", (sid,))),
            ('paiements', self.db.val(
                """
                SELECT COUNT(DISTINCT p.id)
                  FROM client_payment_allocations a
                  JOIN payments p ON p.id=a.payment_id
                 WHERE a.shipment_id=? AND IFNULL(a.active,1)=1 AND IFNULL(p.active,1)=1
                """,
                (sid,),
            )),
        ])
        self.db.exec("UPDATE shipments SET active=0, updated_at=? WHERE id=?", (now_iso(), sid))

    def receive_shipment(self, shipment_id: int, arrival_weight: Any) -> None:
        aw = self._typed_number(arrival_weight, 'Poids net')
        if aw is None or aw <= 0:
            raise ValueError('Veuillez saisir un poids de réception valide (> 0).')
        sid = int(self._editable_row('shipments', shipment_id, 'Expédition introuvable ou supprimée.')['id'])
        with self.db.transaction():
            stid = self.db.val("SELECT id FROM shipment_statuses WHERE label=?", ('Reçu par le partenaire',))
            if not stid:
                stid = self.db.exec(
                    "INSERT INTO shipment_statuses(label, created_at, active) VALUES(?,?,1)",
                    ('Reçu par le partenaire', now_iso()),
                )
            self.db.exec(
                "UPDATE shipments SET arrival_weight=?, received_at=?, status_id=?, updated_at=? WHERE id=?",
                (aw, now_iso(), int(stid), now_iso(), sid),
            )
            self._refresh_after_shipment_change(sid)

    # ------------------------------------------------------------------
    # Invoices CRUD
    # ------------------------------------------------------------------
    def invoice_form_options(self) -> dict[str, Any]:
        shipments = []
        rows = self.db.q(
            """
            SELECT s.id, IFNULL(s.export_no,'') AS export_no, IFNULL(s.trailer_no,'') AS trailer_no,
                   IFNULL(s.date,'') AS date, IFNULL(co.name,'') AS company_name,
                   IFNULL(cli.name,'') AS client_name, IFNULL(par.name,'') AS partner_name,
                   IFNULL(cu.code,'') AS currency_code, IFNULL(s.sale_mode,'') AS sale_mode,
                   IFNULL(inv.invoice_numbers,'') AS invoice_numbers
              FROM shipments s
              LEFT JOIN companies co ON co.id=s.company_id
              LEFT JOIN clients cli ON cli.id=s.client_id
              LEFT JOIN clients par ON par.id=s.partner_id
              LEFT JOIN currencies cu ON cu.id=s.currency_id
              LEFT JOIN (
                  SELECT shipment_id,
                         REPLACE(GROUP_CONCAT(invoice_no), ',', ' | ') AS invoice_numbers
                    FROM (
                        SELECT DISTINCT shipment_id, TRIM(IFNULL(invoice_no,'')) AS invoice_no
                          FROM invoices
                         WHERE IFNULL(active,1)=1
                           AND shipment_id IS NOT NULL
                           AND TRIM(IFNULL(invoice_no,''))<>''
                        UNION
                        SELECT DISTINCT isl.shipment_id, TRIM(IFNULL(i.invoice_no,'')) AS invoice_no
                          FROM invoice_shipment_links isl
                          JOIN invoices i ON i.id=isl.invoice_id
                         WHERE IFNULL(isl.active,1)=1
                           AND IFNULL(i.active,1)=1
                           AND TRIM(IFNULL(i.invoice_no,''))<>''
                    ) invoice_links
                   GROUP BY shipment_id
              ) inv ON inv.shipment_id=s.id
             WHERE IFNULL(s.active,1)=1
             ORDER BY IFNULL(s.date,'') DESC, s.id DESC
            """
        )
        # Clients a shipment can be invoiced to besides its own destination:
        # its final clients and those of its liquidations.
        other_parties: dict[int, set[str]] = {}
        for r in self.db.q(
            """
            SELECT sfc.shipment_id, c.name FROM shipment_final_clients sfc JOIN clients c ON c.id=sfc.client_id
             WHERE IFNULL(sfc.active,1)=1
            UNION
            SELECT pl.shipment_id, c.name FROM partner_liquidations pl JOIN clients c ON c.id=pl.client_id
             WHERE IFNULL(pl.active,1)=1 AND pl.shipment_id IS NOT NULL
            """
        ):
            other_parties.setdefault(int(r['shipment_id']), set()).add(safe_str(r['name']).strip())
        trailer_counts: dict[str, int] = {}
        for r in rows:
            trailer = safe_str(r['trailer_no']).strip()
            if trailer:
                trailer_counts[trailer] = trailer_counts.get(trailer, 0) + 1
        for r in rows:
            sid = int(r['id'])
            export_no = safe_str(r['export_no']).strip() or f"#{sid}"
            trailer = safe_str(r['trailer_no']).strip()
            company_name = safe_str(r['company_name']).strip()
            client_name = safe_str(r['client_name']).strip()
            partner_name = safe_str(r['partner_name']).strip()
            party_name = client_name or partner_name
            date = safe_str(r['date']).strip()
            invoice_numbers = _sorted_unique_strings([part.strip() for part in safe_str(r['invoice_numbers']).split('|') if part.strip()])
            extra = ' | '.join(x for x in [date, trailer, party_name] if x)
            label = f"{export_no} | {extra}" if extra else export_no
            trailer_label = trailer or export_no
            if trailer and trailer_counts.get(trailer, 0) > 1:
                more = ' | '.join(x for x in [company_name, party_name, date] if x)
                if more:
                    trailer_label = f"{trailer} — {more}"
            shipments.append({
                'id': sid,
                'label': label,
                'trailer_label': trailer_label,
                'trailer_no': trailer,
                'export_no': export_no,
                'date': date,
                'company_name': company_name,
                'client_name': client_name,
                'partner_name': partner_name,
                'party_name': party_name,
                'party_names': sorted(({client_name, partner_name} | other_parties.get(sid, set())) - {''}),
                'currency_code': safe_str(r['currency_code']).strip(),
                'sale_mode': safe_str(r['sale_mode']).strip(),
                'invoice_numbers': ' | '.join(invoice_numbers),
            })
        shipments.sort(key=lambda item: (_natural_sort_key(item.get('trailer_no') or item.get('trailer_label') or item.get('export_no') or ''), _natural_sort_key(item.get('export_no') or '')))
        return {
            'companies': self.company_names(),
            'recipient_names': _sorted_unique_strings(self.client_names() + self.partner_names()),
            'currencies': self.currency_codes(),
            'statuses': self.invoice_status_labels(),
            'brands': self.brand_labels(),
            'shipments': shipments,
        }

    def invoice_record_by_id(self, invoice_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT i.*, IFNULL(co.name,'') AS company_name, IFNULL(cl.name,'') AS client_name,
                   IFNULL(rc.name,'') AS recipient_name,
                   IFNULL(cu.code,'') AS currency_code, IFNULL(st.label,'') AS status_label
              FROM invoices i
              LEFT JOIN companies co ON co.id=i.company_id
              LEFT JOIN clients cl ON cl.id=i.client_id
              LEFT JOIN clients rc ON rc.id=i.invoice_recipient_id
              LEFT JOIN currencies cu ON cu.id=i.currency_id
              LEFT JOIN invoice_statuses st ON st.id=i.status_id
             WHERE i.id=?
            """,
            (int(invoice_id),),
        )
        if not row:
            return None
        data = dict(row)
        try:
            linked_liq_rows = self.db.q(
                "SELECT id FROM partner_liquidations WHERE invoice_id=? AND IFNULL(active,1)=1 ORDER BY id",
                (int(invoice_id),),
            )
            linked_liq_ids = [int(r['id']) for r in linked_liq_rows if r['id']]
            data['linked_liquidation_ids'] = linked_liq_ids
            data['linked_liquidation_id'] = linked_liq_ids[0] if linked_liq_ids else None
        except Exception:
            data['linked_liquidation_ids'] = []
            data['linked_liquidation_id'] = None
        items = []
        q = self.db.q(
            """
            SELECT ii.*, IFNULL(b.label,'') AS brand_label
              FROM invoice_items ii
              LEFT JOIN brands b ON b.id=ii.brand_id
             WHERE ii.invoice_id=? AND IFNULL(ii.active,1)=1
             ORDER BY ii.id
            """,
            (int(invoice_id),),
        )
        for r in q:
            items.append(dict(r))
        data['items'] = items
        linked_shipments = self.db.q(
            """
            SELECT isl.shipment_id,
                   IFNULL(s.export_no,'') AS export_no,
                   IFNULL(s.trailer_no,'') AS trailer_no
              FROM invoice_shipment_links isl
              LEFT JOIN shipments s ON s.id=isl.shipment_id
             WHERE isl.invoice_id=? AND IFNULL(isl.active,1)=1
             GROUP BY isl.shipment_id, IFNULL(s.export_no,''), IFNULL(s.trailer_no,'')
             ORDER BY MIN(isl.id)
            """,
            (int(invoice_id),),
        )
        data['linked_shipments'] = [dict(r) for r in linked_shipments]
        linked_ids = [int(r['shipment_id']) for r in linked_shipments if r['shipment_id']]
        if not linked_ids and data.get('shipment_id'):
            linked_ids = [int(data['shipment_id'])]
        data['linked_shipment_ids'] = linked_ids
        trailers = [safe_str(r['trailer_no']).strip() for r in linked_shipments if safe_str(r['trailer_no']).strip()]
        if not trailers and data.get('shipment_id'):
            try:
                trailers = [safe_str(self.db.get_shipment_trailer_no(int(data['shipment_id']))).strip()]
            except Exception:
                trailers = []
        data['remorque'] = ' | '.join(dict.fromkeys([x for x in trailers if x]))
        allocs = self.db.q(
            """
            SELECT a.id, a.invoice_id, a.shipment_id, a.amount
              FROM client_payment_allocations a
              JOIN payments p ON p.id=a.payment_id
             WHERE a.invoice_id=? AND IFNULL(a.active,1)=1 AND IFNULL(p.active,1)=1
            """,
            (int(invoice_id),),
        )
        data['allocations'] = [dict(r) for r in allocs]
        return data

    def liquidation_invoice_line(self, payload: dict[str, Any], seed_item: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Invoice line of a liquidation; description, brand, seal... come from seed_item."""
        qty = self._to_float(payload.get('suggested_qty')) or 0.0
        if qty <= 0:
            return None
        net = round(self._to_float(payload.get('net_amount')) or 0.0, 2)
        unit_price = round(net / qty, 3) if qty else 0.0
        trailer_no = safe_str(payload.get('trailer_no')).strip()
        seed_item = dict(seed_item or {})
        desc = safe_str(seed_item.get('description')).strip()
        if not desc:
            desc = _default_invoice_description(advance=False)
        return {
            'description': desc,
            'brand_label': safe_str(seed_item.get('brand_label')).strip(),
            'unit': safe_str(payload.get('suggested_unit')).strip() or safe_str(seed_item.get('unit')).strip() or ('Kg' if qty > 0 else ''),
            'qty': qty,
            'qty_display': safe_str(seed_item.get('qty_display')).strip(),
            'unit_price': unit_price,
            'total': net,
            'from_shipment': 1 if payload.get('shipment_id') else 0,
            'shipment_id': payload.get('shipment_id') or seed_item.get('shipment_id') or '',
            'frigo': trailer_no or safe_str(seed_item.get('frigo')).strip(),
            'plomb': safe_str(seed_item.get('plomb')).strip(),
            'nb_colis': self._to_int(seed_item.get('nb_colis')),
            'emb': safe_str(seed_item.get('emb')).strip(),
            'poids_brut': self._to_float(seed_item.get('poids_brut')) or 0.0,
            'poids_net': qty,
            'objet': safe_str(seed_item.get('objet')).strip(),
            'variety': safe_str(seed_item.get('variety')).strip(),
        }

    def sync_invoice_from_liquidation(self, liquidation_id: int) -> int | None:
        payload = self.liquidation_invoice_payload(int(liquidation_id))
        if not payload:
            return None
        invoice_id = self._to_int(payload.get('invoice_id'))
        if not invoice_id:
            return None
        invoice = self.invoice_record_by_id(int(invoice_id))
        if not invoice or not int(1 if invoice.get('active') is None else invoice['active']):
            # A deleted invoice must stay deleted.
            return None
        current_items = list(invoice.get('items') or [])
        linked_liquidation_ids = self._normalize_id_list(invoice.get('linked_liquidation_ids') or [])
        effective_payload = payload
        if len(linked_liquidation_ids) > 1:
            grouped_payload = self.grouped_liquidation_invoice_payload(linked_liquidation_ids)
            if grouped_payload:
                effective_payload = grouped_payload
        first_line = self.liquidation_invoice_line(effective_payload, current_items[0] if current_items else None)
        if not first_line:
            return None
        items = [first_line]
        if len(current_items) > 1:
            items.extend(current_items[1:])
        linked_shipment_ids = self._normalize_id_list(invoice.get('linked_shipment_ids') or [])
        if effective_payload.get('shipment_id'):
            linked_shipment_ids = self._normalize_id_list([effective_payload.get('shipment_id')] + linked_shipment_ids)
        sync_payload = {
            'company_name': safe_str(effective_payload.get('company_name')).strip() or safe_str(invoice.get('company_name')).strip(),
            'invoice_no': safe_str(invoice.get('invoice_no')).strip(),
            'date': safe_str(invoice.get('date')).strip() or today_ymd(),
            'client_name': safe_str(effective_payload.get('client_name')).strip() or safe_str(invoice.get('client_name')).strip(),
            'invoice_recipient_mode': safe_str(invoice.get('invoice_recipient_mode')).strip().lower() or 'client',
            'currency_code': safe_str(effective_payload.get('currency_code')).strip() or safe_str(invoice.get('currency_code')).strip(),
            'status_label': safe_str(invoice.get('status_label')).strip(),
            'shipment_id': effective_payload.get('shipment_id') or invoice.get('shipment_id'),
            'shipment_ids': linked_shipment_ids,
            'liquidation_id': linked_liquidation_ids[0] if linked_liquidation_ids else int(liquidation_id),
            'liquidation_ids': linked_liquidation_ids or [int(liquidation_id)],
            'linked_from_shipment': bool(invoice.get('linked_from_shipment')),
            'vat_rate': self._to_float(invoice.get('vat_rate')) or 0.0,
            'discount_rate': self._to_float(invoice.get('discount_rate')) or 0.0,
            'is_ht': bool(invoice.get('is_ht')),
            'notes': safe_str(invoice.get('notes')).strip(),
            'items': items,
        }
        return self.save_invoice(sync_payload, mode='edit', invoice_id=int(invoice_id))

    def sync_linked_invoices_for_shipment(self, shipment_id: int | None) -> None:
        if not shipment_id:
            return
        rows = self.db.q(
            "SELECT id FROM partner_liquidations WHERE shipment_id=? AND invoice_id IS NOT NULL AND IFNULL(active,1)=1",
            (int(shipment_id),),
        )
        for row in rows:
            self._run_derived('sync_invoice_from_liquidation', self.sync_invoice_from_liquidation, int(row['id']))

    def sync_linked_invoices_for_trailer(self, trailer_no: str | None, company_id: int | None = None) -> None:
        trailer_no = safe_str(trailer_no).strip()
        if not trailer_no:
            return
        params: list[Any] = [trailer_no]
        company_filter = ''
        if company_id:
            company_filter = ' AND s.company_id=?'
            params.append(int(company_id))
        rows = self.db.q(
            f"""
            SELECT pl.id
              FROM partner_liquidations pl
              LEFT JOIN shipments s ON s.id=pl.shipment_id
             WHERE pl.invoice_id IS NOT NULL
               AND IFNULL(pl.active,1)=1
               AND UPPER(REPLACE(REPLACE(IFNULL(s.trailer_no,''),' ',''),'-','')) = UPPER(REPLACE(REPLACE(?,' ',''),'-',''))
               {company_filter}
            """,
            tuple(params),
        )
        for row in rows:
            self._run_derived('sync_invoice_from_liquidation', self.sync_invoice_from_liquidation, int(row['id']))

    def save_invoice(self, payload: dict[str, Any], mode: str = 'add', invoice_id: int | None = None) -> int:
        # Atomic: invoice header, items and shipment/liquidation links must all
        # land together. A failure must not leave an invoice with no lines.
        with self.db.transaction():
            return self._save_invoice_impl(payload, mode, invoice_id)

    def _save_invoice_impl(self, payload: dict[str, Any], mode: str = 'add', invoice_id: int | None = None) -> int:
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row('invoices', invoice_id, 'Facture introuvable ou supprimée.')
        # Keep invoice client_id as the operational/final client used for
        # shipment links. Partner-addressed invoices store the partner in
        # invoice_recipient_id.
        company_id = self._reference_id('companies', 'name', payload.get('company_name'), self.active_company_map(), current.get('company_id'))
        recipient_name = safe_str(payload.get('client_name')).strip()
        client_id = self._reference_id('clients', 'name', recipient_name, self.active_clients_map(None), current.get('client_id'))
        currency_id = self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))
        status_id = (
            self._reference_id('invoice_statuses', 'label', payload.get('status_label'), self.active_invoice_status_map(), current.get('status_id'))
            or self._non_paid_invoice_status_id()
        )
        inv_no = safe_str(payload.get('invoice_no')).strip()
        recipient_mode = safe_str(payload.get('invoice_recipient_mode')).strip().lower() or 'client'
        if recipient_mode not in ('client', 'partner'):
            recipient_mode = 'client'
        inv_date = safe_str(payload.get('date')).strip() or today_ymd()
        notes = safe_str(payload.get('notes')).strip()
        if not company_id or not currency_id or not inv_no:
            raise ValueError('Société, client, devise et numéro de facture sont obligatoires.')

        existing = self.db.one(
            "SELECT id FROM invoices WHERE company_id=? AND invoice_no=? AND IFNULL(active,1)=1",
            (int(company_id), inv_no),
        )
        if existing and (mode == 'add' or int(existing['id']) != int(invoice_id or 0)):
            raise ValueError('Ce numéro de facture existe déjà pour cette société.')
        has_payment = bool(current) and self._invoice_has_payment(int(current['id']))
        if has_payment and current.get('currency_id') and int(current['currency_id']) != int(currency_id):
            raise ValueError('Cette facture a déjà des paiements : sa devise ne peut plus être modifiée.')

        vat_rate = self._to_float(payload.get('vat_rate')) or 0.0
        discount_rate = self._to_float(payload.get('discount_rate')) or 0.0
        is_ht = 1 if payload.get('is_ht') else 0
        shipment_ids = self._normalize_id_list(payload.get('shipment_ids') or [])
        ship_id = self._to_int(payload.get('shipment_id'))
        if ship_id and ship_id not in shipment_ids:
            shipment_ids.insert(0, int(ship_id))
        ship_id = shipment_ids[0] if shipment_ids else ship_id
        linked_from_shipment = 1 if payload.get('linked_from_shipment') else 0
        liq_id = self._to_int(payload.get('liquidation_id'))
        liq_ids = self._normalize_id_list(payload.get('liquidation_ids') or [])
        if liq_id and liq_id not in liq_ids:
            liq_ids.insert(0, int(liq_id))
        advance_invoice = bool(payload.get('advance_invoice'))

        recipient_id = int(client_id) if client_id else None
        if recipient_mode == 'partner':
            partner_id = self._reference_id('clients', 'name', recipient_name, self.active_clients_map(True), current.get('invoice_recipient_id'))
            if liq_id:
                partner_id = self._to_int(self.db.val("SELECT partner_id FROM partner_liquidations WHERE id=? AND IFNULL(active,1)=1", (int(liq_id),))) or partner_id
            if not partner_id:
                stored_partner_id = None
                if safe_str(current.get('invoice_recipient_mode')).strip().lower() == 'partner':
                    stored_partner_id = self._to_int(current.get('invoice_recipient_id'))
                same_shipment = not ship_id or ship_id == self._to_int(current.get('shipment_id'))
                partner_id = (
                    (stored_partner_id if same_shipment else None)
                    or self._partner_of_shipments(shipment_ids)
                    or stored_partner_id
                )
            if not partner_id:
                raise ValueError("Aucun partenaire n'est lié à cette expédition/liquidation pour adresser la facture au partenaire.")
            if not client_id:
                client_id = int(partner_id)
            recipient_id = int(partner_id)
        elif not recipient_id:
            raise ValueError('Client de facture introuvable.')

        items = payload.get('items') or []
        if not items:
            raise ValueError('Ajoutez au moins une ligne de facture.')

        normalized_items = []
        ht = 0.0
        for item in items:
            desc = safe_str(item.get('description')).strip()
            qty_display = safe_str(item.get('qty_display')).strip()
            if not desc:
                desc = _default_invoice_description(advance=advance_invoice)
            if not desc:
                continue
            qty = self._to_float(item.get('qty')) or 0.0
            pu = self._to_float(item.get('unit_price')) or 0.0
            if qty_display and qty <= 0:
                qty = 1.0
            if qty_display and not pu:
                pu = 1.0
            total = self._to_float(item.get('total'))
            total = float(total if total is not None else qty * pu)
            ht += total
            normalized_items.append({
                'description': desc,
                # Labels are unique, so an archived brand is still found by name.
                'brand_id': self.db.val("SELECT id FROM brands WHERE label=?", (safe_str(item.get('brand_label')).strip(),)),
                'unit': safe_str(item.get('unit')).strip(),
                'qty': qty,
                'qty_display': qty_display,
                'unit_price': pu,
                'total': total,
                'from_shipment': 1 if item.get('from_shipment') else 0,
                'shipment_id': self._to_int(item.get('shipment_id')),
                'frigo': safe_str(item.get('frigo')).strip() or None,
                'plomb': safe_str(item.get('plomb')).strip() or None,
                'nb_colis': self._to_int(item.get('nb_colis')),
                'emb': safe_str(item.get('emb')).strip() or None,
                'poids_brut': self._to_float(item.get('poids_brut')),
                'poids_net': self._to_float(item.get('poids_net')),
                'objet': safe_str(item.get('objet')).strip() or None,
                'variety': safe_str(item.get('variety')).strip() or None,
                'currency_id': int(currency_id),
            })
        if not normalized_items:
            raise ValueError('Les lignes de facture sont vides.')
        line_shipment_ids = self._normalize_id_list([item.get('shipment_id') for item in normalized_items])
        shipment_ids = self._normalize_id_list(shipment_ids + line_shipment_ids)
        ship_id = shipment_ids[0] if shipment_ids else ship_id

        if liq_ids:
            placeholders = ','.join('?' for _ in liq_ids)
            liq_rows = self.db.q(
                f"""
                SELECT pl.id, pl.shipment_id, IFNULL(co.name,'') AS company_name,
                       IFNULL(cu.code,'') AS currency_code, IFNULL(par.name,'') AS partner_name,
                       IFNULL(s.trailer_no,'') AS trailer_no
                  FROM partner_liquidations pl
                  LEFT JOIN companies co ON co.id=pl.company_id
                  LEFT JOIN currencies cu ON cu.id=pl.currency_id
                  LEFT JOIN clients par ON par.id=pl.partner_id
                  LEFT JOIN shipments s ON s.id=pl.shipment_id
                 WHERE IFNULL(pl.active,1)=1 AND pl.id IN ({placeholders})
                """,
                tuple(int(x) for x in liq_ids),
            )
            found_liq_ids = {int(r['id']) for r in liq_rows if r['id']}
            if found_liq_ids != set(liq_ids):
                raise ValueError("Certaines liquidations sélectionnées sont introuvables.")
            liq_shipment_ids = {int(r['shipment_id']) for r in liq_rows if self._to_int(r['shipment_id'])}
            liq_company_names = {safe_str(r['company_name']).strip() for r in liq_rows if safe_str(r['company_name']).strip()}
            liq_currency_codes = {safe_str(r['currency_code']).strip() for r in liq_rows if safe_str(r['currency_code']).strip()}
            liq_partner_names = {safe_str(r['partner_name']).strip() for r in liq_rows if safe_str(r['partner_name']).strip()}
            liq_trailer_keys = {re.sub(r'[\s\-]+', '', safe_str(r['trailer_no']).strip().upper()) for r in liq_rows if safe_str(r['trailer_no']).strip()}
            if len(liq_shipment_ids) > 1:
                raise ValueError("Une facture groupée ne peut regrouper que des liquidations de la même expédition.")
            if len(liq_trailer_keys) > 1:
                raise ValueError("Une facture groupée ne peut regrouper que des liquidations de la même remorque.")
            if len(liq_company_names) > 1 or (liq_company_names and safe_str(payload.get('company_name')).strip() not in liq_company_names):
                raise ValueError("Les liquidations sélectionnées n'appartiennent pas toutes à la même société.")
            if len(liq_currency_codes) > 1 or (liq_currency_codes and safe_str(payload.get('currency_code')).strip() not in liq_currency_codes):
                raise ValueError("Les liquidations sélectionnées n'utilisent pas toutes la même devise.")
            if recipient_mode == 'partner' and len(liq_partner_names) > 1:
                raise ValueError("Les liquidations sélectionnées doivent concerner le même partenaire.")
            if liq_shipment_ids:
                shipment_ids = self._normalize_id_list(list(liq_shipment_ids) + shipment_ids)
                ship_id = shipment_ids[0] if shipment_ids else ship_id

        ttc = (ht * (1 - discount_rate / 100.0)) * (1 + (0 if is_ht else vat_rate / 100.0))
        nowts = now_iso()
        if mode == 'add':
            iid = self.db.exec(
                """INSERT INTO invoices(company_id,invoice_no,date,client_id,currency_id,invoice_recipient_mode,invoice_recipient_id,vat_rate,discount_rate,notes,status_id,total_ht,total_ttc,is_ht,shipment_id,linked_from_shipment,created_at,updated_at,active)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                (int(company_id), inv_no, inv_date, int(client_id), int(currency_id), recipient_mode, recipient_id, float(vat_rate), float(discount_rate), notes or None, int(status_id), float(ht), float(ttc), int(is_ht), ship_id, linked_from_shipment, nowts, nowts),
            )
        else:
            iid = int(current['id'])
            self.db.exec(
                """UPDATE invoices SET company_id=?,invoice_no=?,date=?,client_id=?,currency_id=?,invoice_recipient_mode=?,invoice_recipient_id=?,vat_rate=?,discount_rate=?,notes=?,status_id=?,total_ht=?,total_ttc=?,is_ht=?,shipment_id=?,linked_from_shipment=?,updated_at=? WHERE id=?""",
                (int(company_id), inv_no, inv_date, int(client_id), int(currency_id), recipient_mode, recipient_id, float(vat_rate), float(discount_rate), notes or None, int(status_id), float(ht), float(ttc), int(is_ht), ship_id, linked_from_shipment, nowts, iid),
            )
            self.db.exec("DELETE FROM invoice_items WHERE invoice_id=?", (iid,))
        self.db.exec("DELETE FROM invoice_shipment_links WHERE invoice_id=?", (int(iid),))

        for item in normalized_items:
            self.db.exec(
                """INSERT INTO invoice_items(invoice_id,description,brand_id,unit,qty,qty_display,unit_price,total,from_shipment,shipment_id,frigo,plomb,nb_colis,emb,poids_brut,poids_net,objet,variety,currency_id,created_at,active)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                (
                    int(iid), item['description'], item['brand_id'], item['unit'] or None, float(item['qty']), item['qty_display'] or None, float(item['unit_price']), float(item['total']),
                    int(item['from_shipment']), item['shipment_id'], item['frigo'], item['plomb'], item['nb_colis'], item['emb'],
                    item['poids_brut'], item['poids_net'], item['objet'], item['variety'], item['currency_id'], nowts,
                ),
            )
        link_pairs: list[tuple[int, int | None]] = []
        explicit_linked_shipments: set[int] = set()
        if liq_ids:
            placeholders = ','.join('?' for _ in liq_ids)
            liq_link_rows = self.db.q(
                f"""
                SELECT id, shipment_id
                  FROM partner_liquidations
                 WHERE IFNULL(active,1)=1
                   AND id IN ({placeholders})
                """,
                tuple(int(x) for x in liq_ids),
            )
            for row in liq_link_rows:
                lid = self._to_int(row['id'])
                sid = self._to_int(row['shipment_id'])
                if not lid or not sid:
                    continue
                link_pairs.append((int(sid), int(lid)))
                explicit_linked_shipments.add(int(sid))
        for linked_shipment_id in shipment_ids:
            sid = self._to_int(linked_shipment_id)
            if not sid:
                continue
            if int(sid) in explicit_linked_shipments:
                continue
            link_pairs.append((int(sid), self._unique_active_liquidation_id_for_shipment(int(sid))))
        seen_link_pairs: set[tuple[int, int | None]] = set()
        for linked_shipment_id, linked_liquidation_id in link_pairs:
            pair = (int(linked_shipment_id), int(linked_liquidation_id) if linked_liquidation_id else None)
            if pair in seen_link_pairs:
                continue
            seen_link_pairs.add(pair)
            self.db.exec(
                "INSERT INTO invoice_shipment_links(invoice_id, shipment_id, liquidation_id, created_at, active) VALUES(?,?,?,?,1)",
                (int(iid), int(linked_shipment_id), pair[1], nowts),
            )
        self.db.exec("UPDATE partner_liquidations SET invoice_id=NULL, updated_at=? WHERE invoice_id=? AND IFNULL(active,1)=1", (nowts, int(iid)))
        if liq_ids:
            placeholders = ','.join('?' for _ in liq_ids)
            self.db.exec(
                f"UPDATE partner_liquidations SET invoice_id=?, updated_at=? WHERE id IN ({placeholders}) AND IFNULL(active,1)=1",
                (int(iid), nowts, *[int(x) for x in liq_ids]),
            )
        if has_payment:
            # The recorded payments decide: a new total can turn « Payée » into
            # « Partielle » and back. Without any payment the status chosen in
            # the form is kept.
            self._sync_invoice_payment_status(int(iid))
        return int(iid)

    def deactivate_invoice(self, invoice_id: int) -> None:
        """Delete an unpaid invoice and release the liquidations it covered."""
        iid = int(invoice_id)
        if self._invoice_has_payment(iid):
            raise ValueError(
                "Suppression impossible : des paiements sont enregistrés sur cette facture. "
                "Supprimez ou modifiez d'abord ces paiements."
            )
        nowts = now_iso()
        with self.db.transaction():
            self.db.exec("UPDATE invoices SET active=0, updated_at=? WHERE id=?", (nowts, iid))
            self.db.exec("UPDATE invoice_shipment_links SET active=0 WHERE invoice_id=?", (iid,))
            self.db.exec("UPDATE partner_liquidations SET invoice_id=NULL, updated_at=? WHERE invoice_id=?", (nowts, iid))

    # ------------------------------------------------------------------
    # Client payments CRUD
    # ------------------------------------------------------------------
    def payment_form_options(self) -> dict[str, Any]:
        partner_names = self.partner_names()
        shipment_due_map: dict[int, float] = {}
        try:
            for debt_row in self.debt_records(search='', company='Toutes', client='Tous', kind='all'):
                sid = self._to_int(debt_row.get('shipment_id'))
                if not sid:
                    continue
                shipment_due_map[int(sid)] = round(
                    float(shipment_due_map.get(int(sid), 0.0) or 0.0) + float(debt_row.get('due') or 0.0),
                    2,
                )
        except Exception:
            shipment_due_map = {}
        invoices = []
        rows = self.db.q(
            """
            SELECT i.id, IFNULL(i.invoice_no,'') AS invoice_no, IFNULL(cl.name,'') AS client_name,
                   IFNULL(rc.name,'') AS recipient_name, IFNULL(i.invoice_recipient_mode,'client') AS recipient_mode,
                   IFNULL(cl.is_partner,0) AS client_is_partner, IFNULL(rc.is_partner,0) AS recipient_is_partner,
                   IFNULL(co.name,'') AS company_name, IFNULL(cu.code,'') AS currency_code,
                   ROUND(IFNULL(i.total_ttc,0),2) AS total_ttc
              FROM invoices i
              LEFT JOIN clients cl ON cl.id=i.client_id
              LEFT JOIN clients rc ON rc.id=i.invoice_recipient_id
              LEFT JOIN companies co ON co.id=i.company_id
              LEFT JOIN currencies cu ON cu.id=i.currency_id
             WHERE IFNULL(i.active,1)=1
             ORDER BY i.date DESC, i.id DESC
            """
        )
        for r in rows:
            due = self.db.get_invoice_due(int(r['id']))
            recipient_mode = safe_str(r['recipient_mode']).strip().lower() or 'client'
            client_name = safe_str(r['client_name']).strip()
            recipient_name = safe_str(r['recipient_name']).strip()
            party_name = recipient_name if recipient_mode == 'partner' and recipient_name else client_name
            party_is_partner = bool(int(r['client_is_partner'] or 0)) or bool(int(r['recipient_is_partner'] or 0)) or (party_name in partner_names)
            invoices.append({
                'id': int(r['id']),
                'invoice_no': safe_str(r['invoice_no']),
                'label': f"{safe_str(r['invoice_no'])} | {party_name} | Reste {money(due)} {safe_str(r['currency_code'])}",
                'client_name': client_name,
                'recipient_name': recipient_name,
                'party_name': party_name,
                'recipient_mode': recipient_mode,
                'party_is_partner': party_is_partner,
                'company_name': safe_str(r['company_name']),
                'currency_code': safe_str(r['currency_code']),
                'due': float(due),
            })
        invoices.sort(
            key=lambda item: (
                _natural_sort_key(item.get('invoice_no') or ''),
                _natural_sort_key(item.get('company_name') or ''),
                _natural_sort_key(item.get('party_name') or item.get('client_name') or ''),
                _natural_sort_key(item.get('label') or ''),
            )
        )
        shipments = []
        for r in self.db.q(
            """
            SELECT s.id AS id, IFNULL(s.export_no,'') AS export_no, IFNULL(s.trailer_no,'') AS trailer_no,
                   IFNULL(s.truck_no,'') AS truck_no, IFNULL(cl.name,'') AS client_name,
                   IFNULL(COALESCE(NULLIF(MAX(plpar.name), ''), par.name),'') AS partner_name,
                   IFNULL(s.sale_mode,'') AS sale_mode,
                   IFNULL(co.name,'') AS company_name
              FROM shipments s
              LEFT JOIN clients cl ON cl.id=s.client_id
              LEFT JOIN clients par ON par.id=s.partner_id
              LEFT JOIN partner_liquidations pl ON pl.shipment_id=s.id AND IFNULL(pl.active,1)=1
              LEFT JOIN clients plpar ON plpar.id=pl.partner_id
              LEFT JOIN companies co ON co.id=s.company_id
             WHERE IFNULL(s.active,1)=1
             GROUP BY s.id
             ORDER BY s.date DESC, s.id DESC
            """
        ):
            export_no = safe_str(r['export_no']).strip() or f"#{int(r['id'])}"
            trailer = safe_str(r['trailer_no']).strip()
            truck = safe_str(r['truck_no']).strip()
            display = trailer or truck or export_no
            extra = ' | '.join([x for x in [truck if truck and trailer and truck != trailer else '', export_no] if x])
            shipments.append({
                'id': int(r['id']),
                'label': f"{display} | {extra}" if extra else display,
                'client_name': safe_str(r['client_name']).strip(),
                'partner_name': safe_str(r['partner_name']).strip(),
                'sale_mode': safe_str(r['sale_mode']).strip(),
                'company_name': safe_str(r['company_name']).strip(),
                'trailer_no': trailer,
                'truck_no': truck,
                'export_no': export_no,
                'due': float(shipment_due_map.get(int(r['id']), 0.0) or 0.0),
                # Neither liquidation nor invoice yet: it can still receive a transfer.
                'no_debt_yet': int(r['id']) not in shipment_due_map,
            })
        shipments.sort(key=lambda item: (_natural_sort_key(item.get('trailer_no') or item.get('truck_no') or item.get('export_no') or item.get('label')), _natural_sort_key(item.get('export_no')), _natural_sort_key(item.get('label'))))
        return {
            'clients': _sorted_unique_strings(self.client_names() + self.partner_names()),
            'partners': partner_names,
            'companies': self.company_names(),
            'currencies': self.currency_codes(),
            'methods': self.payment_method_labels(),
            'invoices': invoices,
            'shipments': shipments,
        }

    def _infer_partner_payer_id_from_payment_payload(self, payload: dict[str, Any]) -> int | None:
        partner_ids: set[int] = set()
        invoice_ids = [
            int(iid)
            for iid in (
                self._to_int(item.get('invoice_id'))
                for item in (payload.get('invoice_allocations') or [])
            )
            if iid
        ]
        shipment_ids = [
            int(sid)
            for sid in (
                self._to_int(item.get('shipment_id'))
                for item in (payload.get('shipment_allocations') or [])
            )
            if sid
        ]

        if invoice_ids:
            placeholders = ','.join('?' for _ in invoice_ids)
            rows = self.db.q(
                f"""
                SELECT DISTINCT partner_id
                  FROM (
                        SELECT rc.id AS partner_id
                          FROM invoices i
                          JOIN clients rc ON rc.id=i.invoice_recipient_id AND IFNULL(rc.is_partner,0)=1
                         WHERE i.id IN ({placeholders})
                        UNION
                        SELECT cl.id AS partner_id
                          FROM invoices i
                          JOIN clients cl ON cl.id=i.client_id AND IFNULL(cl.is_partner,0)=1
                         WHERE i.id IN ({placeholders})
                        UNION
                        SELECT pl.partner_id
                          FROM invoices i
                          JOIN partner_liquidations pl
                            ON IFNULL(pl.active,1)=1
                           AND (pl.invoice_id=i.id OR (i.shipment_id IS NOT NULL AND pl.shipment_id=i.shipment_id))
                         WHERE i.id IN ({placeholders})
                           AND pl.partner_id IS NOT NULL AND pl.partner_id<>0
                        UNION
                        SELECT pl2.partner_id
                          FROM invoice_shipment_links isl
                          JOIN partner_liquidations pl2 ON pl2.shipment_id=isl.shipment_id AND IFNULL(pl2.active,1)=1
                         WHERE isl.invoice_id IN ({placeholders})
                           AND IFNULL(isl.active,1)=1
                           AND pl2.partner_id IS NOT NULL AND pl2.partner_id<>0
                       )
                 WHERE partner_id IS NOT NULL AND partner_id<>0
                """,
                tuple(invoice_ids * 4),
            )
            partner_ids.update(int(row['partner_id']) for row in rows if self._to_int(row['partner_id']))

        if shipment_ids:
            placeholders = ','.join('?' for _ in shipment_ids)
            rows = self.db.q(
                f"""
                SELECT DISTINCT partner_id
                  FROM partner_liquidations
                 WHERE shipment_id IN ({placeholders})
                   AND IFNULL(active,1)=1
                   AND partner_id IS NOT NULL
                   AND partner_id<>0
                """,
                tuple(shipment_ids),
            )
            if not rows:
                rows = self.db.q(
                    f"""
                    SELECT DISTINCT partner_id
                      FROM shipments
                     WHERE id IN ({placeholders})
                       AND partner_id IS NOT NULL
                       AND partner_id<>0
                    """,
                    tuple(shipment_ids),
                )
            partner_ids.update(int(row['partner_id']) for row in rows if self._to_int(row['partner_id']))

        if len(partner_ids) == 1:
            return next(iter(partner_ids))
        if len(partner_ids) > 1:
            raise ValueError("Plusieurs partenaires sont concernés. Choisissez le partenaire payeur dans le champ Client.")
        return None

    def payment_record_by_id(self, payment_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT p.*, IFNULL(cl.name,'') AS client_name, IFNULL(co.name,'') AS company_name,
                   IFNULL(i.invoice_no,'') AS invoice_no, IFNULL(cu.code,'') AS currency_code,
                   IFNULL(pm.label,'') AS method_label,
                   ROUND(COALESCE(p.received_bank, IFNULL(p.amount,0) - IFNULL(p.transfer_fee,0)),2) AS received_bank_calc
              FROM payments p
              LEFT JOIN invoices i ON i.id=p.invoice_id
              LEFT JOIN clients cl ON cl.id=COALESCE(
                  p.client_id,
                  CASE
                      WHEN IFNULL(i.invoice_recipient_mode,'client')='partner' AND i.invoice_recipient_id IS NOT NULL THEN i.invoice_recipient_id
                      ELSE i.client_id
                  END
              )
              LEFT JOIN companies co ON co.id=COALESCE(p.company_id, i.company_id)
              LEFT JOIN currencies cu ON cu.id=p.currency_id
              LEFT JOIN payment_methods pm ON pm.id=p.method_id
             WHERE p.id=?
            """,
            (int(payment_id),),
        )
        if not row:
            return None
        data = dict(row)
        if data.get('received_bank') is None:
            data['received_bank'] = data.get('received_bank_calc')
        allocs = self.db.q(
            """
            SELECT a.*, IFNULL(i.invoice_no,'') AS alloc_invoice_no, IFNULL(s.export_no,'') AS alloc_export_no
              FROM client_payment_allocations a
              LEFT JOIN invoices i ON i.id=a.invoice_id
              LEFT JOIN shipments s ON s.id=a.shipment_id
             WHERE a.payment_id=? AND IFNULL(a.active,1)=1
             ORDER BY a.id
            """,
            (int(payment_id),),
        )
        data['allocations'] = [dict(r) for r in allocs]
        return data

    def save_payment(self, payload: dict[str, Any], mode: str = 'add', payment_id: int | None = None) -> int:
        # Atomic: the payment row, its allocations and the invoice-status sync
        # must all succeed together or not at all.
        with self.db.transaction():
            return self._save_payment_impl(payload, mode, payment_id)

    def _save_payment_impl(self, payload: dict[str, Any], mode: str = 'add', payment_id: int | None = None) -> int:
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row('payments', payment_id, 'Paiement introuvable ou supprimé.')

        payer_name = safe_str(payload.get('client_name')).strip()
        payer_type = safe_str(payload.get('payer_type')).strip().upper()
        payer_is_partner = payer_type.startswith('PART')
        if payer_is_partner:
            client_id = self._reference_id('clients', 'name', payer_name, self.active_clients_map(True), current.get('client_id'))
            if not client_id:
                client_id = self._infer_partner_payer_id_from_payment_payload(payload)
                if client_id:
                    row = self.db.one("SELECT name FROM clients WHERE id=?", (int(client_id),))
                    payer_name = safe_str(row['name']).strip() if row else payer_name
        else:
            client_id = self._reference_id('clients', 'name', payer_name, self.active_clients_map(None), current.get('client_id'))
        company_id = self._reference_id('companies', 'name', payload.get('company_name'), self.active_company_map(), current.get('company_id'))
        currency_id = self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))
        method_id = self._reference_id('payment_methods', 'label', payload.get('method_label'), self.active_payment_method_map(), current.get('method_id'))
        amount = self._to_float(payload.get('amount'))
        transfer_fee = self._to_float(payload.get('transfer_fee'))
        if not client_id or not company_id or not currency_id or amount is None or amount <= 0:
            if payer_is_partner:
                raise ValueError('Partenaire payeur, société, devise et montant valide sont obligatoires.')
            raise ValueError('Client, société, devise et montant valide sont obligatoires.')
        transfer_fee = float(transfer_fee or 0.0)
        if transfer_fee < 0:
            raise ValueError("Les frais d'envoi ne peuvent pas être négatifs.")
        if transfer_fee - float(amount) > EPS_PAYMENT:
            raise ValueError("Les frais d'envoi ne peuvent pas dépasser le montant du transfert.")
        received_bank = self._to_float(payload.get('received_bank'))
        if received_bank is None:
            received_bank = max(float(amount) - float(transfer_fee), 0.0)
        received_bank = float(received_bank or 0.0)
        if received_bank < 0:
            raise ValueError("Le montant reçu en banque ne peut pas être négatif.")
        if received_bank - float(amount) > EPS_PAYMENT:
            raise ValueError("Le montant reçu en banque ne peut pas dépasser le montant du transfert.")

        kind = safe_str(payload.get('payment_kind') or 'INVOICE').upper()
        if kind not in {'INVOICE', 'ADVANCE', 'UNASSIGNED'}:
            kind = 'INVOICE'
        pay_date = safe_str(payload.get('date')).strip() or today_ymd()
        notes = safe_str(payload.get('notes')).strip()
        bank_ref = safe_str(payload.get('bank_ref')).strip()
        nowts = now_iso()
        pid = int(current.get('id') or 0)
        original_invoice_id = None
        original_alloc_by_invoice: dict[int, float] = {}
        previous_invoice_ids = self._payment_related_invoice_ids(pid) if pid else []
        if pid:
            original_invoice_id = self._to_int(current.get('invoice_id'))
            for alloc_row in self.db.q(
                """
                SELECT invoice_id, ROUND(SUM(IFNULL(amount,0)),2) AS amount
                  FROM client_payment_allocations
                 WHERE payment_id=? AND IFNULL(active,1)=1 AND invoice_id IS NOT NULL
                 GROUP BY invoice_id
                """,
                (pid,),
            ):
                iid = self._to_int(alloc_row['invoice_id'])
                if iid:
                    original_alloc_by_invoice[int(iid)] = float(alloc_row['amount'] or 0.0)

        affected_invoice_ids: set[int] = set(previous_invoice_ids)
        if kind == 'INVOICE':
            invoice_id = self._to_int(payload.get('invoice_id'))
            if not invoice_id:
                raise ValueError('Facture obligatoire pour ce type de paiement.')
            self._require_payable_invoice(int(invoice_id), int(currency_id))
            due = float(self.db.get_invoice_due(int(invoice_id)))
            if pid:
                due += self._payment_share_on_invoice(pid, int(invoice_id))
            if amount - due > EPS_PAYMENT:
                raise ValueError('Montant dépasse le reste dû de la facture.')
            if mode == 'add':
                pid = int(self.db.exec(
                    """INSERT INTO payments(invoice_id, company_id, client_id, payment_kind, method_id, amount, transfer_fee, received_bank, currency_id, date, notes, bank_ref, created_at, active)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                    (int(invoice_id), int(company_id), int(client_id), 'INVOICE', method_id, float(amount), float(transfer_fee), float(received_bank), int(currency_id), pay_date, notes or None, bank_ref or None, nowts),
                ))
            else:
                self.db.exec(
                    "UPDATE payments SET invoice_id=?, company_id=?, client_id=?, payment_kind='INVOICE', method_id=?, amount=?, transfer_fee=?, received_bank=?, currency_id=?, date=?, notes=?, bank_ref=?, active=1 WHERE id=?",
                    (int(invoice_id), int(company_id), int(client_id), method_id, float(amount), float(transfer_fee), float(received_bank), int(currency_id), pay_date, notes or None, bank_ref or None, int(pid)),
                )
                self.db.exec("DELETE FROM client_payment_allocations WHERE payment_id=?", (int(pid),))
                if original_alloc_by_invoice and original_invoice_id and int(original_invoice_id) == int(invoice_id):
                    reapplied_ids = self._apply_invoice_allocations_to_payment(
                        int(pid),
                        float(amount),
                        sorted(original_alloc_by_invoice.keys()),
                        created_at=nowts,
                    )
                    for alloc_invoice_id in reapplied_ids:
                        affected_invoice_ids.add(int(alloc_invoice_id))
            affected_invoice_ids.add(int(invoice_id))
        elif kind == 'ADVANCE':
            liquidation_by_shipment = self._payment_liquidations_by_shipment(pid)
            invoice_allocs = []
            shipment_allocs = []
            alloc_sum = 0.0
            for item in payload.get('invoice_allocations') or []:
                iid = self._to_int(item.get('invoice_id'))
                aval = self._to_float(item.get('amount')) or 0.0
                if not iid or aval <= 0:
                    continue
                self._require_payable_invoice(int(iid), int(currency_id))
                due = float(self.db.get_invoice_due(int(iid)))
                if pid:
                    due += self._payment_share_on_invoice(pid, int(iid))
                if aval - due > EPS_PAYMENT:
                    raise ValueError(f'Montant ventilé dépasse le reste dû (facture {iid}).')
                alloc_sum += aval
                invoice_allocs.append((int(iid), float(aval)))
            for item in payload.get('shipment_allocations') or []:
                sid = self._to_int(item.get('shipment_id'))
                aval = self._to_float(item.get('amount'))
                aval = max(float(aval if aval is not None else 0.0), 0.0)
                if not sid:
                    continue
                self._require_payable_shipment(int(sid), int(currency_id))
                alloc_sum += aval
                shipment_allocs.append((int(sid), float(aval)))
            if alloc_sum - float(amount) > EPS_PAYMENT:
                raise ValueError('Le total ventilé dépasse le montant du paiement.')
            if float(amount) - alloc_sum > max(EPS_PAYMENT, 3.0):
                raise ValueError('Le total ventilé doit couvrir le montant du paiement. Utilisez un virement non affecté pour laisser un solde à rattacher plus tard.')
            if mode == 'add':
                pid = int(self.db.exec(
                    """INSERT INTO payments(invoice_id, company_id, client_id, payment_kind, method_id, amount, transfer_fee, received_bank, currency_id, date, notes, bank_ref, created_at, active)
                           VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                    (int(company_id), int(client_id), 'ADVANCE', method_id, float(amount), float(transfer_fee), float(received_bank), int(currency_id), pay_date, notes or None, bank_ref or None, nowts),
                ))
            else:
                # The form does not show the advance invoice this payment settles: keep it.
                was_advance = safe_str(current.get('payment_kind')).upper() == 'ADVANCE'
                settled_invoice_id = original_invoice_id if was_advance else None
                self.db.exec(
                    "UPDATE payments SET invoice_id=?, company_id=?, client_id=?, payment_kind='ADVANCE', method_id=?, amount=?, transfer_fee=?, received_bank=?, currency_id=?, date=?, notes=?, bank_ref=?, active=1 WHERE id=?",
                    (settled_invoice_id, int(company_id), int(client_id), method_id, float(amount), float(transfer_fee), float(received_bank), int(currency_id), pay_date, notes or None, bank_ref or None, int(pid)),
                )
                self.db.exec("DELETE FROM client_payment_allocations WHERE payment_id=?", (int(pid),))
            for iid, aval in invoice_allocs:
                linked_liquidation_id = self._unique_liquidation_id_for_invoice(int(iid))
                self.db.exec(
                    "INSERT INTO client_payment_allocations(payment_id, invoice_id, shipment_id, liquidation_id, amount, created_at, active) VALUES(?,?,?,?,?,?,1)",
                    (int(pid), iid, None, linked_liquidation_id, float(aval), nowts),
                )
                affected_invoice_ids.add(int(iid))
            for sid, aval in shipment_allocs:
                linked_liquidation_id = liquidation_by_shipment.get(int(sid)) or self._unique_active_liquidation_id_for_shipment(int(sid))
                self.db.exec(
                    "INSERT INTO client_payment_allocations(payment_id, invoice_id, shipment_id, liquidation_id, amount, created_at, active) VALUES(?,?,?,?,?,?,1)",
                    (int(pid), None, sid, linked_liquidation_id, float(aval), nowts),
                )
        else:
            if mode == 'add':
                pid = int(self.db.exec(
                    """INSERT INTO payments(invoice_id, company_id, client_id, payment_kind, method_id, amount, transfer_fee, received_bank, currency_id, date, notes, bank_ref, created_at, active)
                            VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                    (int(company_id), int(client_id), 'UNASSIGNED', method_id, float(amount), float(transfer_fee), float(received_bank), int(currency_id), pay_date, notes or None, bank_ref or None, nowts),
                ))
            else:
                self.db.exec(
                    "UPDATE payments SET invoice_id=NULL, company_id=?, client_id=?, payment_kind='UNASSIGNED', method_id=?, amount=?, transfer_fee=?, received_bank=?, currency_id=?, date=?, notes=?, bank_ref=?, active=1 WHERE id=?",
                    (int(company_id), int(client_id), method_id, float(amount), float(transfer_fee), float(received_bank), int(currency_id), pay_date, notes or None, bank_ref or None, int(pid)),
                )
                self.db.exec("DELETE FROM client_payment_allocations WHERE payment_id=?", (int(pid),))
        for iid in sorted(affected_invoice_ids):
            self._sync_invoice_payment_status(int(iid))
        return int(pid)

    def deactivate_payment(self, payment_id: int) -> None:
        affected_invoice_ids = self._payment_related_invoice_ids(payment_id)
        with self.db.transaction():
            self.db.exec("UPDATE payments SET active=0 WHERE id=?", (int(payment_id),))
            for iid in affected_invoice_ids:
                self._sync_invoice_payment_status(int(iid))

    # ------------------------------------------------------------------
    # Partner CRUD
    # ------------------------------------------------------------------

    def company_records(self) -> list[dict[str, Any]]:
        cols = set(self.db.table_columns('companies'))
        sel = ["id", "IFNULL(name,'') AS name"]
        for col in ('address', 'nif', 'rc', 'bank_name', 'rib', 'swift', 'invoice_template'):
            if col in cols:
                sel.append(f"IFNULL({col},'') AS {col}")
            else:
                sel.append(f"'' AS {col}")
        rows = self.db.q(f"SELECT {', '.join(sel)} FROM companies WHERE IFNULL(active,1)=1 ORDER BY name")
        return [dict(r) for r in rows]

    def company_record_by_id(self, record_id: int) -> dict[str, Any] | None:
        cols = set(self.db.table_columns('companies'))
        sel = ["id", "IFNULL(name,'') AS name"]
        for col in ('address', 'nif', 'rc', 'bank_name', 'rib', 'swift', 'invoice_template'):
            if col in cols:
                sel.append(f"IFNULL({col},'') AS {col}")
            else:
                sel.append(f"'' AS {col}")
        row = self.db.one(f"SELECT {', '.join(sel)} FROM companies WHERE id=?", (int(record_id),))
        return dict(row) if row else None

    def save_company(self, payload: dict[str, Any], mode: str = 'add', record_id: int | None = None) -> int:
        cols = set(self.db.table_columns('companies'))
        name = safe_str(payload.get('name')).strip()
        if not name:
            raise ValueError('Nom société obligatoire.')
        existing = self.db.one("SELECT id FROM companies WHERE name=? AND IFNULL(active,1)=1", (name,))
        if existing and (mode == 'add' or int(existing['id']) != int(record_id or 0)):
            raise ValueError('Cette société existe déjà.')
        values = {
            'name': name,
            'address': safe_str(payload.get('address')).strip() or None,
            'nif': safe_str(payload.get('nif')).strip() or None,
            'rc': safe_str(payload.get('rc')).strip() or None,
            'bank_name': safe_str(payload.get('bank_name')).strip() or None,
            'rib': safe_str(payload.get('rib')).strip() or None,
            'swift': safe_str(payload.get('swift')).strip() or None,
            'invoice_template': safe_str(payload.get('invoice_template')).strip().upper() or None,
        }
        allowed = ['name'] + [c for c in ('address','nif','rc','bank_name','rib','swift','invoice_template') if c in cols]
        if mode == 'add':
            fields = allowed[:]
            vals = [values.get(f) for f in fields]
            if 'created_at' in cols:
                fields.append('created_at'); vals.append(now_iso())
            if 'updated_at' in cols:
                fields.append('updated_at'); vals.append(now_iso())
            if 'active' in cols:
                fields.append('active'); vals.append(1)
            qmarks = ','.join('?' for _ in fields)
            return int(self.db.exec(f"INSERT INTO companies({','.join(fields)}) VALUES({qmarks})", tuple(vals)))
        set_fields = []
        vals = []
        for f in allowed:
            set_fields.append(f"{f}=?")
            vals.append(values.get(f))
        if 'updated_at' in cols:
            set_fields.append('updated_at=?'); vals.append(now_iso())
        company_id = int(self._editable_row('companies', record_id, 'Société introuvable ou supprimée.')['id'])
        vals.append(company_id)
        self.db.exec(f"UPDATE companies SET {', '.join(set_fields)} WHERE id=?", tuple(vals))
        return company_id

    def deactivate_company(self, company_id: int) -> None:
        cols = set(self.db.table_columns('companies'))
        if 'active' in cols:
            if 'updated_at' in cols:
                self.db.exec("UPDATE companies SET active=0, updated_at=? WHERE id=?", (now_iso(), int(company_id)))
            else:
                self.db.exec("UPDATE companies SET active=0 WHERE id=?", (int(company_id),))
        else:
            raise ValueError('La table companies ne supporte pas la désactivation logique.')

    def partner_record_by_id(self, kind: str, record_id: int) -> dict[str, Any] | None:
        if kind == 'clients':
            r = self.db.one("SELECT * FROM clients WHERE id=?", (int(record_id),))
            if not r:
                return None
            data = dict(r)
            data['is_partner'] = bool(r['is_partner']) or safe_str(r['role']).lower() == 'partner'   # as in the lists
            company = self.db.one("SELECT name FROM companies WHERE id=?", (r['company_id'],)) if r['company_id'] else None
            data['company_name'] = safe_str(company['name']) if company else ''
            return data
        if kind == 'suppliers':
            r = self.db.one("SELECT * FROM suppliers WHERE id=?", (int(record_id),))
            if not r:
                return None
            data = dict(r)
            company = self.db.one("SELECT name FROM companies WHERE id=?", (r['company_id'],)) if r['company_id'] else None
            cat = self.db.one("SELECT label FROM supplier_categories WHERE id=?", (r['category_id'],)) if r['category_id'] else None
            data['company_name'] = safe_str(company['name']) if company else ''
            data['category_label'] = safe_str(cat['label']) if cat else safe_str(r['category'])
            return data
        r = self.db.one("SELECT * FROM transporters WHERE id=?", (int(record_id),))
        if not r:
            return None
        data = dict(r)
        company = self.db.one("SELECT name FROM companies WHERE id=?", (r['company_id'],)) if self.table_has_column('transporters','company_id') and r['company_id'] else None
        data['company_name'] = safe_str(company['name']) if company else ''
        return data

    def partner_form_options(self, kind: str) -> dict[str, Any]:
        data = {'companies': self.company_names()}
        if kind == 'suppliers':
            rows = self.db.q("SELECT label FROM supplier_categories WHERE IFNULL(active,1)=1 ORDER BY label")
            data['categories'] = _sorted_unique_strings([safe_str(r[0]) for r in rows])
        return data

    def save_partner(self, kind: str, payload: dict[str, Any], mode: str = 'add', record_id: int | None = None) -> int:
        name = safe_str(payload.get('name')).strip()
        if not name:
            raise ValueError('Nom obligatoire.')
        table = {'clients': 'clients', 'suppliers': 'suppliers'}.get(kind, 'transporters')
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row(table, record_id, 'Fiche introuvable ou supprimée.')
            record_id = int(current['id'])
        # Every form links records by name, so two active records cannot share one.
        wanted = name.casefold()
        for row in self.db.q(f"SELECT id, name FROM {table} WHERE IFNULL(active,1)=1 AND id<>?", (int(record_id or 0) if current else 0,)):
            if safe_str(row['name']).strip().casefold() == wanted:
                raise ValueError(f"Le nom « {name} » est déjà utilisé.")
        company_id = self._reference_id('companies', 'name', payload.get('company_name'), self.active_company_map(), current.get('company_id'))
        nowts = now_iso()
        if kind == 'clients':
            is_partner = 1 if payload.get('is_partner') else 0
            role = 'partner' if is_partner else 'client'
            values = (
                company_id, name,
                safe_str(payload.get('legal_form')).strip() or None,
                safe_str(payload.get('address')).strip() or None,
                safe_str(payload.get('city')).strip() or None,
                safe_str(payload.get('country')).strip() or None,
                safe_str(payload.get('phone')).strip() or None,
                safe_str(payload.get('email')).strip() or None,
                safe_str(payload.get('nif')).strip() or None,
                safe_str(payload.get('nis')).strip() or None,
                safe_str(payload.get('rc')).strip() or None,
                safe_str(payload.get('art_impo')).strip() or None,
                safe_str(payload.get('rib')).strip() or None,
                is_partner, role,
            )
            if mode == 'add':
                return int(self.db.exec(
                    """INSERT INTO clients(company_id,name,legal_form,address,city,country,phone,email,nif,nis,rc,art_impo,rib,is_partner,role,created_at,active)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                    values + (nowts,),
                ))
            self.db.exec(
                """UPDATE clients SET company_id=?,name=?,legal_form=?,address=?,city=?,country=?,phone=?,email=?,nif=?,nis=?,rc=?,art_impo=?,rib=?,is_partner=?,role=? WHERE id=?""",
                values + (int(record_id or 0),),
            )
            return int(record_id or 0)
        if kind == 'suppliers':
            cat_label = safe_str(payload.get('category_label')).strip()
            cat_id = None
            if cat_label:
                row = self.db.one("SELECT id FROM supplier_categories WHERE label=?", (cat_label,))
                if row:
                    cat_id = int(row['id'])
            values = (
                company_id, name, cat_label or None, cat_id,
                safe_str(payload.get('address')).strip() or None,
                safe_str(payload.get('city')).strip() or None,
                safe_str(payload.get('country')).strip() or None,
                safe_str(payload.get('phone')).strip() or None,
                safe_str(payload.get('email')).strip() or None,
                safe_str(payload.get('nif')).strip() or None,
                safe_str(payload.get('nis')).strip() or None,
                safe_str(payload.get('rc')).strip() or None,
                safe_str(payload.get('art_impo')).strip() or None,
                safe_str(payload.get('rib')).strip() or None,
                safe_str(payload.get('legal_form')).strip() or None,
            )
            if mode == 'add':
                return int(self.db.exec(
                    """INSERT INTO suppliers(company_id,name,category,category_id,address,city,country,phone,email,nif,nis,rc,art_impo,rib,legal_form,created_at,active)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                    values + (nowts,),
                ))
            self.db.exec(
                """UPDATE suppliers SET company_id=?,name=?,category=?,category_id=?,address=?,city=?,country=?,phone=?,email=?,nif=?,nis=?,rc=?,art_impo=?,rib=?,legal_form=? WHERE id=?""",
                values + (int(record_id or 0),),
            )
            return int(record_id or 0)
        if mode == 'add':
            archived_id = self.db.val("SELECT id FROM transporters WHERE name=? AND IFNULL(active,1)=0", (name,))
            if archived_id:
                # Transporter names are unique in the database: bring the archived one back.
                self.db.exec("UPDATE transporters SET active=1 WHERE id=?", (int(archived_id),))
                mode, record_id = 'edit', int(archived_id)
        if mode == 'add':
            if self.table_has_column('transporters', 'created_at') and self.table_has_column('transporters', 'company_id'):
                return int(self.db.exec(
                    "INSERT INTO transporters(company_id,name,phone,created_at,active) VALUES(?,?,?,?,1)",
                    (company_id, name, safe_str(payload.get('phone')).strip() or None, nowts),
                ))
            if self.table_has_column('transporters', 'company_id'):
                return int(self.db.exec(
                    "INSERT INTO transporters(company_id,name,phone,active) VALUES(?,?,?,1)",
                    (company_id, name, safe_str(payload.get('phone')).strip() or None),
                ))
            return int(self.db.exec(
                "INSERT INTO transporters(name,phone,active) VALUES(?,?,1)",
                (name, safe_str(payload.get('phone')).strip() or None),
            ))
        if self.table_has_column('transporters', 'company_id'):
            self.db.exec(
                "UPDATE transporters SET company_id=?,name=?,phone=?,active=1 WHERE id=?",
                (company_id, name, safe_str(payload.get('phone')).strip() or None, int(record_id or 0)),
            )
        else:
            self.db.exec(
                "UPDATE transporters SET name=?,phone=?,active=1 WHERE id=?",
                (name, safe_str(payload.get('phone')).strip() or None, int(record_id or 0)),
            )
        return int(record_id or 0)

    def deactivate_partner(self, kind: str, record_id: int) -> None:
        table = {'clients': 'clients', 'suppliers': 'suppliers', 'transporters': 'transporters'}[kind]
        self.db.exec(f"UPDATE {table} SET active=0 WHERE id=?", (int(record_id),))

    # ------------------------------------------------------------------
    # Purchases / dossiers / expenses / customs
    # ------------------------------------------------------------------
    def dossier_record_by_id(self, dossier_id: int) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM dossiers WHERE id=?", (int(dossier_id),))
        return dict(row) if row else None

    def save_dossier(self, payload: dict[str, Any], mode: str = 'add', dossier_id: int | None = None) -> int:
        ref = safe_str(payload.get('reference')).strip()
        if not ref:
            raise ValueError('Référence dossier obligatoire.')
        ptype = safe_str(payload.get('partner_type')).strip().lower() or None
        partner_id = None
        partner_name = safe_str(payload.get('partner_name')).strip()
        if ptype == 'supplier':
            partner_id = self.active_supplier_map(False).get(partner_name)
        elif ptype == 'client':
            partner_id = self.active_clients_map(None).get(partner_name)
        vals = (
            safe_str(payload.get('type')).strip() or None,
            ptype,
            partner_id,
            ref,
            safe_str(payload.get('date')).strip() or today_ymd(),
            safe_str(payload.get('notes')).strip() or None,
        )
        if mode == 'add':
            return int(self.db.exec(
                "INSERT INTO dossiers(type,partner_type,partner_id,reference,date,notes,created_at,active) VALUES(?,?,?,?,?,?,?,1)",
                vals + (now_iso(),),
            ))
        self.db.exec(
            "UPDATE dossiers SET type=?,partner_type=?,partner_id=?,reference=?,date=?,notes=?,active=1 WHERE id=?",
            vals + (int(dossier_id or 0),),
        )
        return int(dossier_id or 0)

    def deactivate_dossier(self, dossier_id: int) -> None:
        self.db.exec("UPDATE dossiers SET active=0 WHERE id=?", (int(dossier_id),))

    def supplier_invoice_record_by_id(self, record_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT si.*, IFNULL(s.name,'') AS supplier_name, IFNULL(co.name,'') AS company_name,
                   IFNULL(cu.code,'') AS currency_code, IFNULL(d.reference,'') AS dossier_ref
              FROM supplier_invoices si
              JOIN suppliers s ON s.id=si.supplier_id
              LEFT JOIN companies co ON co.id=si.company_id
              LEFT JOIN currencies cu ON cu.id=si.currency_id
              LEFT JOIN dossiers d ON d.id=si.dossier_id
             WHERE si.id=?
            """,
            (int(record_id),),
        )
        return dict(row) if row else None

    def save_supplier_invoice(self, payload: dict[str, Any], mode: str = 'add', record_id: int | None = None) -> int:
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row('supplier_invoices', record_id, 'Facture fournisseur introuvable ou supprimée.')
        company_id = self._reference_id('companies', 'name', payload.get('company_name'), self.active_company_map(), current.get('company_id'))
        supplier_id = self._reference_id('suppliers', 'name', payload.get('supplier_name'), self.active_supplier_map(False), current.get('supplier_id'))
        currency_id = (
            self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))
            or self._first_active_currency_id()
        )
        dossier_id = self._reference_id('dossiers', 'reference', payload.get('dossier_ref'), self.active_dossier_map(), current.get('dossier_id'))
        total = self._to_float(payload.get('total'))
        if not company_id or not supplier_id or total is None or total <= 0:
            raise ValueError('Société, fournisseur et montant valide sont obligatoires.')
        vals = (
            supplier_id, company_id,
            safe_str(payload.get('date')).strip() or today_ymd(),
            safe_str(payload.get('reference')).strip() or None,
            float(total), currency_id, dossier_id,
            safe_str(payload.get('notes')).strip() or None,
        )
        if mode == 'add':
            return int(self.db.exec(
                "INSERT INTO supplier_invoices(supplier_id,company_id,date,reference,total,currency_id,dossier_id,notes,created_at,active) VALUES(?,?,?,?,?,?,?,?,?,1)",
                vals + (now_iso(),),
            ))
        self.db.exec(
            "UPDATE supplier_invoices SET supplier_id=?,company_id=?,date=?,reference=?,total=?,currency_id=?,dossier_id=?,notes=?,active=1 WHERE id=?",
            vals + (int(record_id or 0),),
        )
        return int(record_id or 0)

    def deactivate_supplier_invoice(self, record_id: int) -> None:
        self.db.exec("UPDATE supplier_invoices SET active=0 WHERE id=?", (int(record_id),))

    def supplier_payment_record_by_id(self, record_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT sp.*, IFNULL(si.reference,'') AS reference, IFNULL(s.name,'') AS supplier_name,
                   IFNULL(cu.code,'') AS currency_code, IFNULL(d.reference,'') AS dossier_ref
              FROM supplier_invoice_payments sp
              JOIN supplier_invoices si ON si.id=sp.supplier_invoice_id
              JOIN suppliers s ON s.id=si.supplier_id
              LEFT JOIN currencies cu ON cu.id=sp.currency_id
              LEFT JOIN dossiers d ON d.id=sp.dossier_id
             WHERE sp.id=?
            """,
            (int(record_id),),
        )
        return dict(row) if row else None

    def save_supplier_payment(self, payload: dict[str, Any], mode: str = 'add', record_id: int | None = None) -> int:
        invoice_id = self._to_int(payload.get('supplier_invoice_id'))
        if not invoice_id:
            raise ValueError('Facture fournisseur obligatoire.')
        amount = self._to_float(payload.get('amount'))
        if amount is None or amount <= 0:
            raise ValueError('Montant invalide.')
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row('supplier_invoice_payments', record_id, 'Règlement fournisseur introuvable ou supprimé.')
        invoice = self._editable_row('supplier_invoices', invoice_id, 'Facture fournisseur introuvable ou supprimée.')
        due = float(self.db.get_supplier_invoice_due(int(invoice_id)))
        if current and int(current['supplier_invoice_id'] or 0) == int(invoice_id):
            due += float(current['amount'] or 0)
        if amount - due > EPS_PAYMENT:
            raise ValueError('Montant dépasse le reste dû de la facture fournisseur.')
        currency_id = (
            self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))
            or self._to_int(invoice.get('currency_id'))
        )
        if currency_id and invoice.get('currency_id') and int(currency_id) != int(invoice['currency_id']):
            raise ValueError('La devise du règlement doit être celle de la facture fournisseur.')
        dossier_id = self._reference_id('dossiers', 'reference', payload.get('dossier_ref'), self.active_dossier_map(), current.get('dossier_id'))
        vals = (
            int(invoice_id),
            safe_str(payload.get('date')).strip() or today_ymd(),
            float(amount),
            currency_id,
            safe_str(payload.get('method')).strip() or None,
            safe_str(payload.get('bank_ref')).strip() or None,
            dossier_id,
            safe_str(payload.get('notes')).strip() or None,
        )
        if mode == 'add':
            return int(self.db.exec(
                "INSERT INTO supplier_invoice_payments(supplier_invoice_id,date,amount,currency_id,method,bank_ref,dossier_id,notes,created_at,active) VALUES(?,?,?,?,?,?,?,?,?,1)",
                vals + (now_iso(),),
            ))
        self.db.exec(
            "UPDATE supplier_invoice_payments SET supplier_invoice_id=?,date=?,amount=?,currency_id=?,method=?,bank_ref=?,dossier_id=?,notes=?,active=1 WHERE id=?",
            vals + (int(record_id or 0),),
        )
        return int(record_id or 0)

    def deactivate_supplier_payment(self, record_id: int) -> None:
        self.db.exec("UPDATE supplier_invoice_payments SET active=0 WHERE id=?", (int(record_id),))

    def expense_record_by_id(self, record_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT e.*, IFNULL(co.name,'') AS company_name, IFNULL(s.name,'') AS supplier_name,
                   IFNULL(ec.label,'') AS category_label, IFNULL(cu.code,'') AS currency_code,
                   IFNULL(pm.label,'') AS method_label
              FROM expenses e
              LEFT JOIN companies co ON co.id=e.company_id
              LEFT JOIN suppliers s ON s.id=e.supplier_id
              LEFT JOIN expense_categories ec ON ec.id=e.category_id
              LEFT JOIN currencies cu ON cu.id=e.currency_id
              LEFT JOIN payment_methods pm ON pm.id=e.method_id
             WHERE e.id=?
            """,
            (int(record_id),),
        )
        return dict(row) if row else None

    def save_expense(self, payload: dict[str, Any], mode: str = 'add', record_id: int | None = None) -> int:
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row('expenses', record_id, 'Dépense introuvable ou supprimée.')
        company_id = self._reference_id('companies', 'name', payload.get('company_name'), self.active_company_map(), current.get('company_id'))
        category_id = self._reference_id('expense_categories', 'label', payload.get('category_label'), self.active_expense_category_map(), current.get('category_id'))
        supplier_id = self._reference_id('suppliers', 'name', payload.get('supplier_name'), self.active_supplier_map(False), current.get('supplier_id'))
        currency_id = (
            self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))
            or self._first_active_currency_id()
        )
        method_id = self._reference_id('payment_methods', 'label', payload.get('method_label'), self.active_payment_method_map(), current.get('method_id'))
        amount = self._to_float(payload.get('amount'))
        if not company_id or not category_id or not supplier_id or amount is None or amount <= 0:
            raise ValueError('Société, catégorie, fournisseur et montant valide sont obligatoires.')
        vals = (
            company_id,
            safe_str(payload.get('date')).strip() or today_ymd(),
            supplier_id,
            category_id,
            currency_id,
            float(amount),
            self._to_float(payload.get('paid_amount')) or 0.0,
            method_id,
            safe_str(payload.get('bank_ref')).strip() or None,
            safe_str(payload.get('notes')).strip() or None,
        )
        if mode == 'add':
            return int(self.db.exec(
                "INSERT INTO expenses(company_id,date,supplier_id,category_id,currency_id,amount,paid_amount,method_id,bank_ref,notes,created_at,active) VALUES(?,?,?,?,?,?,?,?,?,?,?,1)",
                vals + (now_iso(),),
            ))
        self.db.exec(
            "UPDATE expenses SET company_id=?,date=?,supplier_id=?,category_id=?,currency_id=?,amount=?,paid_amount=?,method_id=?,bank_ref=?,notes=?,active=1 WHERE id=?",
            vals + (int(record_id or 0),),
        )
        return int(record_id or 0)

    def deactivate_expense(self, record_id: int) -> None:
        self.db.exec("UPDATE expenses SET active=0 WHERE id=?", (int(record_id),))

    def save_partner_operation(self, payload: dict[str, Any], record_id: int | None = None) -> int:
        """Money between a partner and one of their clients, on one sale or on none."""
        current = self._editable_row('partner_operations', record_id, 'Opération introuvable ou supprimée.') if record_id else {}
        kind = safe_str(payload.get('kind')).upper() or 'RECEIPT'
        partner_id = self._reference_id('clients', 'name', payload.get('partner_name'), self.active_clients_map(True), current.get('partner_id'))
        client_id = self._reference_id('clients', 'name', payload.get('client_name'), self.active_clients_map(None), current.get('client_id'))
        currency_id = self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))
        liquidation_id = self._to_int(payload.get('liquidation_id'))
        amount = round(float(payload.get('amount') or 0), 2)
        if kind not in ('RECEIPT', 'REFUND', 'CUSTOMS'):
            raise ValueError(f"Type d'opération inconnu : {kind}")
        if not partner_id or not client_id or not currency_id or amount <= 0:
            raise ValueError('Partenaire, client, devise et montant valide sont obligatoires.')
        if kind == 'CUSTOMS' and not liquidation_id:
            raise ValueError('Remorque obligatoire pour une douane payée par le client.')
        if liquidation_id:
            sale = self.db.one('SELECT partner_id, client_id, currency_id FROM partner_liquidations WHERE id=? AND IFNULL(active,1)=1', (liquidation_id,))
            if not sale or (sale['partner_id'], sale['client_id']) != (partner_id, client_id):
                raise ValueError("Cette remorque n'est pas une vente de ce partenaire à ce client.")
            if sale['currency_id'] and sale['currency_id'] != currency_id:
                raise ValueError('La devise doit être celle de la liquidation.')
        values = (kind, partner_id, client_id, liquidation_id, safe_str(payload.get('date')).strip() or today_ymd(), amount, currency_id,
                  int(bool(payload.get('settled')) and bool(liquidation_id)), safe_str(payload.get('bank_ref')).strip(), safe_str(payload.get('notes')).strip(), now_iso())
        if record_id:
            self.db.exec('UPDATE partner_operations SET kind=?,partner_id=?,client_id=?,liquidation_id=?,date=?,amount=?,currency_id=?,settled=?,bank_ref=?,notes=?,updated_at=? WHERE id=?',
                         (*values, int(record_id)))
            return int(record_id)
        return int(self.db.exec(
            'INSERT INTO partner_operations(kind,partner_id,client_id,liquidation_id,date,amount,currency_id,settled,bank_ref,notes,updated_at,created_at,active) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1)',
            (*values, values[-1])))

    def deactivate_partner_operation(self, record_id: int) -> None:
        self.db.exec('UPDATE partner_operations SET active=0 WHERE id=?', (int(record_id),))

    def pay_company_as_partner(self, payload: dict[str, Any], sale: dict[str, Any] | None = None) -> int:
        """A transfer of the partner to a company, saved with the payments of that company.

        ``sale`` is the trailer it pays. What is above the debt of the trailer becomes an advance, so the
        whole transfer is recorded even when the amount is wrong.
        """
        amount = round(float(payload.get('amount') or 0), 2)
        header = {**payload, 'payer_type': 'PARTENAIRE', 'client_name': payload.get('partner_name')}
        due = round(float(sale['due']), 2) if sale else 0.0
        covered = min(amount, due)
        payment_id = 0
        with self.db.transaction():
            if covered > 0:
                single = self._unique_active_liquidation_id_for_shipment(int(sale['shipment_id'])) if sale['shipment_id'] else None
                target = {'shipment_allocations': [{'shipment_id': sale['shipment_id'], 'amount': covered}]}
                if not single:
                    invoice = self.db.one("SELECT id FROM invoices WHERE invoice_no=? AND IFNULL(active,1)=1 AND company_id=(SELECT company_id FROM partner_liquidations WHERE id=?)",
                                          (sale['invoice_no'], int(sale['liquidation_id'])))
                    if not invoice:
                        raise ValueError('Remorque vendue à plusieurs clients : créez sa facture avant de la payer.')
                    target = {'invoice_allocations': [{'invoice_id': invoice['id'], 'amount': covered}]}
                payment_id = self.save_payment({**header, **target, 'payment_kind': 'ADVANCE', 'amount': covered})
            if amount - covered > 0.004 or not payment_id:
                advance_id = self.save_payment({**header, 'payment_kind': 'UNASSIGNED', 'amount': round(amount - covered, 2)})
                payment_id = payment_id or advance_id
        return payment_id

    def customs_record_by_id(self, record_id: int) -> dict[str, Any] | None:
        row = self.db.one(
            """
            SELECT cc.*, IFNULL(co.name,'') AS company_name, IFNULL(cl.name,'') AS client_name,
                   IFNULL(s.name,'') AS supplier_name, IFNULL(cu.code,'') AS currency_code
              FROM customs_clearances cc
              LEFT JOIN companies co ON co.id=cc.company_id
              LEFT JOIN clients cl ON cl.id=cc.client_id
              LEFT JOIN suppliers s ON s.id=cc.supplier_id
              LEFT JOIN currencies cu ON cu.id=cc.currency_id
             WHERE cc.id=?
            """,
            (int(record_id),),
        )
        return dict(row) if row else None

    def save_customs(self, payload: dict[str, Any], mode: str = 'add', record_id: int | None = None) -> int:
        current: dict[str, Any] = {}
        if mode != 'add':
            current = self._editable_row('customs_clearances', record_id, 'Dédouanement introuvable ou supprimé.')
        company_id = self._reference_id('companies', 'name', payload.get('company_name'), self.active_company_map(), current.get('company_id'))
        client_id = self._reference_id('clients', 'name', payload.get('client_name'), self.active_clients_map(None), current.get('client_id'))
        supplier_id = self._reference_id('suppliers', 'name', payload.get('supplier_name'), self.active_supplier_map(False), current.get('supplier_id'))
        currency_id = (
            self._reference_id('currencies', 'code', payload.get('currency_code'), self.active_currency_map(), current.get('currency_id'))
            or self._first_active_currency_id()
        )
        trailer_no = safe_str(payload.get('trailer_no')).strip()
        amount = self._to_float(payload.get('amount'))
        if not company_id or not client_id or not supplier_id or not trailer_no or amount is None or amount <= 0:
            raise ValueError('Société, client, remorque, fournisseur et montant valide sont obligatoires.')
        inv_no = safe_str(payload.get('invoice_no')).strip()
        inv_date = safe_str(payload.get('invoice_date')).strip() or today_ymd()
        op_date = inv_date
        tva_auto = self._to_float(payload.get('tva_auto_amount'))
        note = safe_str(payload.get('notes')).strip()
        old_shipment_id = self._to_int(current.get('shipment_id'))
        same_link = bool(old_shipment_id) and (
            (company_id, client_id, trailer_no, inv_date)
            == (current.get('company_id'), current.get('client_id'), safe_str(current.get('trailer_no')).strip(), safe_str(current.get('invoice_date')).strip())
        )
        if same_link and self.db.one("SELECT id FROM shipments WHERE id=? AND IFNULL(active,1)=1", (int(old_shipment_id),)):
            # Correcting an amount or a note must not move the customs cost to
            # another shipment of the same remorque entered in the meantime.
            shipment_id = old_shipment_id
        else:
            shipment_id = self.db.resolve_customs_shipment_id(company_id, trailer_no, inv_date, client_id)
        ref = inv_no if inv_no else f"Dédouanement {trailer_no} {inv_date}".strip()
        auto_note = f"Dédouanement | Client: {safe_str(payload.get('client_name')).strip()} | Remorque: {trailer_no}".strip()
        if note:
            auto_note += f" | {note}"
        nowts = now_iso()
        supplier_invoice_id = self._to_int(current.get('supplier_invoice_id'))
        with self.db.transaction():
            if supplier_invoice_id:
                # avoid reducing below already paid
                paid_existing = float(self.db.one("SELECT IFNULL(SUM(amount),0) AS paid FROM supplier_invoice_payments WHERE supplier_invoice_id=? AND IFNULL(active,1)=1", (int(supplier_invoice_id),))['paid'] or 0)
                if paid_existing > 0 and float(amount) + EPS_PAYMENT < paid_existing:
                    raise ValueError('Montant < déjà payé (facture fournisseur)')
                self.db.exec(
                    "UPDATE supplier_invoices SET supplier_id=?, company_id=?, date=?, reference=?, total=?, currency_id=?, notes=?, active=1 WHERE id=?",
                    (supplier_id, company_id, inv_date, ref, float(amount), currency_id, auto_note, int(supplier_invoice_id)),
                )
            else:
                supplier_invoice_id = int(self.db.exec(
                    "INSERT INTO supplier_invoices(supplier_id,company_id,date,reference,total,currency_id,notes,created_at,active) VALUES(?,?,?,?,?,?,?,?,1)",
                    (supplier_id, company_id, inv_date, ref, float(amount), currency_id, auto_note, nowts),
                ))
            vals = (
                op_date, company_id, client_id, shipment_id, trailer_no, supplier_id,
                inv_no or None, inv_date, float(amount), currency_id, tva_auto,
                int(supplier_invoice_id), note or None,
            )
            if mode == 'add':
                cid = int(self.db.exec(
                    """INSERT INTO customs_clearances(date,company_id,client_id,shipment_id,trailer_no,supplier_id,invoice_no,invoice_date,amount,currency_id,tva_auto_amount,supplier_invoice_id,notes,created_at,updated_at,active)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                    vals + (nowts, nowts),
                ))
            else:
                cid = int(current['id'])
                self.db.exec(
                    """UPDATE customs_clearances SET date=?,company_id=?,client_id=?,shipment_id=?,trailer_no=?,supplier_id=?,invoice_no=?,invoice_date=?,amount=?,currency_id=?,tva_auto_amount=?,supplier_invoice_id=?,notes=?,updated_at=? WHERE id=?""",
                    vals + (nowts, cid),
                )
        self._refresh_after_customs_change({shipment_id, old_shipment_id}, trailer_no, company_id)
        return cid

    def _refresh_after_customs_change(self, shipment_ids: set[int | None], trailer_no: Any, company_id: int | None) -> None:
        """Recompute the liquidations, then the invoices, that carry this customs cost."""
        linked = sorted(int(sid) for sid in shipment_ids if sid)
        for sid in linked:
            self._run_derived('recompute_liquidation_for_shipment', self.db.recompute_liquidation_for_shipment, sid)
            self.sync_linked_invoices_for_shipment(sid)
        if not linked:
            self._run_derived('recompute_liquidations_for_trailer', self.db.recompute_liquidations_for_trailer, trailer_no, company_id)
            self.sync_linked_invoices_for_trailer(trailer_no, company_id=company_id)

    def deactivate_customs(self, record_id: int) -> None:
        """Delete a customs entry with the supplier invoice created for it."""
        row = self.db.one("SELECT shipment_id, trailer_no, company_id, supplier_invoice_id FROM customs_clearances WHERE id=?", (int(record_id),))
        if not row:
            return
        with self.db.transaction():
            self.db.exec("UPDATE customs_clearances SET active=0, updated_at=? WHERE id=?", (now_iso(), int(record_id)))
            if row['supplier_invoice_id']:
                # Kept when a settlement is recorded on it: that money was really paid.
                self.db.exec(
                    """
                    UPDATE supplier_invoices SET active=0
                     WHERE id=?
                       AND NOT EXISTS (SELECT 1 FROM supplier_invoice_payments sp
                                        WHERE sp.supplier_invoice_id=supplier_invoices.id AND IFNULL(sp.active,1)=1)
                    """,
                    (int(row['supplier_invoice_id']),),
                )
        self._refresh_after_customs_change({self._to_int(row['shipment_id'])}, row['trailer_no'], self._to_int(row['company_id']))

    # ------------------------------------------------------------------
    # Carrier debt edits
    # ------------------------------------------------------------------
    def carrier_debt_record_by_shipment(self, shipment_id: int) -> dict[str, Any] | None:
        """Stored carrier debt of a shipment, each fee, date and note on its own.

        carrier_debts_rows() only gives totals: a form filled from them would
        save the total of the fees as the base fee and lose the rest.
        """
        row = self.db.one(
            """
            SELECT s.id AS shipment_id, IFNULL(cur.code,'') AS currency, cd.transport_cost, cd.transfer_fee,
                   cd.advance_amount, cd.advance_fee1, cd.advance_date1, cd.advance_note1,
                   cd.advance_amount2, cd.advance_fee2, cd.advance_date2, cd.advance_note2, cd.closed_flag
              FROM shipments s
              LEFT JOIN carrier_debts cd ON cd.shipment_id=s.id AND IFNULL(cd.active,1)=1
              LEFT JOIN currencies cur ON cur.id=COALESCE(cd.currency_id, s.currency_id)
             WHERE s.id=? AND IFNULL(s.active,1)=1
            """,
            (int(shipment_id),),
        )
        if not row:
            return None
        data = dict(row)
        data['extra_payment_rows'] = self.db.carrier_payment_details(int(shipment_id))
        return data

    def save_carrier_debt(self, shipment_id: int, payload: dict[str, Any]) -> None:
        currency_id = (
            self._reference_id(
                'currencies', 'code', payload.get('currency_code'), self.active_currency_map(),
                self.db.val("SELECT currency_id FROM carrier_debts WHERE shipment_id=?", (int(shipment_id),)),
            )
            or self._first_active_currency_id()
        )
        extra_rows = []
        for number, row in enumerate(payload.get('extra_payments') or [], start=1):
            label = f'Paiement supplémentaire {number}'
            amt = self._typed_number(row.get('amount'), label) or 0.0
            fee = self._typed_number(row.get('transfer_fee'), label) or 0.0
            pdate = self._typed_date(row.get('pay_date'), label)
            note = safe_str(row.get('note')).strip() or None
            if amt <= 0 and fee <= 0 and not pdate and not note:
                continue
            extra_rows.append({'amount': amt, 'transfer_fee': fee, 'pay_date': pdate, 'note': note})
        with self.db.transaction():
            self.db.save_carrier_debt(
                int(shipment_id),
                float(self._to_float(payload.get('transport_cost')) or 0.0),
                int(currency_id),
                float(self._to_float(payload.get('transfer_fee')) or 0.0),
                float(self._to_float(payload.get('advance_amount')) or 0.0),
                float(self._to_float(payload.get('advance_amount2')) or 0.0),
                float(self._to_float(payload.get('advance_fee1')) or 0.0),
                safe_str(payload.get('advance_date1')).strip() or None,
                safe_str(payload.get('advance_note1')).strip() or None,
                float(self._to_float(payload.get('advance_fee2')) or 0.0),
                safe_str(payload.get('advance_date2')).strip() or None,
                safe_str(payload.get('advance_note2')).strip() or None,
                1 if payload.get('closed_flag') else 0,
            )
            self.db.replace_carrier_payment_details(int(shipment_id), extra_rows)
