"""Every document of a shipment in one PDF: invoice, liquidation, payments, customs, shipment papers.

An entry is a row of the merge page: ``{'kind': 'shipment', 'id': 12}``, or, for an advance
invoice that has no shipment yet, ``{'kind': 'invoice', 'id': 7}``. Archived files are used as
they are. An invoice or a liquidation that was never archived is created on the spot. A file that
cannot be added is reported by its name and does not stop the export.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from pypdf import PdfReader, PdfWriter

from app.invoice_template_export import ExcelSession, export_invoice_pdf
from app.liquidation_pdf import generate_liquidation_pdf
from app.output_files import deliver, free_path, safe_filename, with_extension

GROUPS = ('invoice', 'liquidation', 'payments', 'customs', 'shipments')
PICTURES = {'.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff', '.webp'}
_LONGEST_SIDE = 3508   # pixels: an A4 page at 300 dpi; larger photos are reduced to it


@dataclass
class BundleResult:
    created: list[str] = field(default_factory=list)
    documents: int = 0
    warnings: list[str] = field(default_factory=list)
    without_excel: bool = False   # an invoice had to be drawn on the simple model
    cancelled: bool = False


def _ids(rows: Iterable[Any]) -> list[int]:
    return [int(row['id']) for row in rows]


def _marks(ids: Sequence[int]) -> str:
    return ','.join('?' * len(ids))


def _title(db, kind: str, record_id: int) -> str:
    """The trailer of a shipment, or the number of an advance invoice."""
    if kind == 'invoice':
        return str(db.val("SELECT TRIM(IFNULL(invoice_no,'')) FROM invoices WHERE id=?", (record_id,)) or f'Facture {record_id}')
    return str(db.val("SELECT TRIM(IFNULL(trailer_no,'')) FROM shipments WHERE id=?", (record_id,)) or f'Remorque {record_id}')


class _Documents:
    """The files of one entry after another, in the order of the chosen groups."""

    def __init__(self, repository, groups: Sequence[str], shipment_doc_types: Sequence[str] | None, folder: str, excel: ExcelSession, result: BundleResult):
        self.repository, self.db = repository, repository.db
        self.groups, self.shipment_doc_types = groups, shipment_doc_types
        self.folder, self.excel, self.result = folder, excel, result

    def paths(self, kind: str, record_id: int) -> list[str]:
        if kind == 'invoice':
            shipments, invoices = self._shipments_of(record_id), [record_id]
        else:
            shipments, invoices = [record_id], self._invoices_of(record_id)
        found = [path for group in self.groups for path in getattr(self, f'_{group}')(shipments, invoices)]
        return list(dict.fromkeys(found))

    # -- links --------------------------------------------------------------
    def _shipments_of(self, invoice_id: int) -> list[int]:
        return _ids(self.db.q(
            """
            SELECT s.id FROM shipments s
             WHERE IFNULL(s.active,1)=1
               AND s.id IN (SELECT shipment_id FROM invoices WHERE id=?
                            UNION SELECT shipment_id FROM invoice_shipment_links WHERE invoice_id=? AND IFNULL(active,1)=1
                            UNION SELECT shipment_id FROM partner_liquidations WHERE invoice_id=? AND IFNULL(active,1)=1)
             ORDER BY TRIM(IFNULL(s.trailer_no,'')), s.id
            """, (invoice_id, invoice_id, invoice_id),
        ))

    def _invoices_of(self, shipment_id: int) -> list[int]:
        return _ids(self.db.q(
            """
            SELECT i.id FROM invoices i
             WHERE IFNULL(i.active,1)=1
               AND (i.shipment_id=? OR i.id IN (SELECT invoice_id FROM invoice_shipment_links WHERE shipment_id=? AND IFNULL(active,1)=1))
             ORDER BY IFNULL(i.invoice_no,''), i.id
            """, (shipment_id, shipment_id),
        ))

    # -- groups -------------------------------------------------------------
    def _attachments(self, entity: str, record_id: int, doc_types: Sequence[str] = (), only: bool = False) -> list[str]:
        """Archived files, first by document type in the given order, then by name."""
        rank = {doc_type: position for position, doc_type in enumerate(doc_types)}
        files = [file for file in self.repository.attachment_records(entity, record_id) if file['path'] and (not only or file['doc_type'] in rank)]
        files.sort(key=lambda file: (rank.get(file['doc_type'], len(rank)), file['filename'].upper(), file['id']))
        return [file['path'] for file in files]

    def _create(self, kind: str, record_id: int, title: str, write: Callable[[str], Any]) -> list[str]:
        """A document that was never archived. Two rows of the export may need the same one."""
        path = os.path.join(self.folder, f'{kind}_{record_id}.pdf')
        try:
            if not os.path.exists(path):
                write(path)
        except Exception as exc:
            self.result.warnings.append(f'{title} : {exc}')
            return []
        return [path]

    def _write_invoice(self, invoice_id: int, path: str) -> None:
        if export_invoice_pdf(self.db, invoice_id, path, self.excel).without_excel:
            self.result.without_excel = True

    def _invoice(self, _shipments: list[int], invoices: list[int]) -> list[str]:
        paths = []
        for invoice_id in invoices:
            archived = self.db.list_attachments('invoice', invoice_id, 'FACTURE_PDF')   # the latest first
            title = _title(self.db, 'invoice', invoice_id)
            paths += [archived[0][3]] if archived else self._create('facture', invoice_id, title, partial(self._write_invoice, invoice_id))
        return paths

    def _liquidation(self, shipments: list[int], _invoices: list[int]) -> list[str]:
        rows = self.db.q(
            f"SELECT id FROM partner_liquidations WHERE IFNULL(active,1)=1 AND shipment_id IN ({_marks(shipments)}) ORDER BY IFNULL(doc_date,''), id",
            tuple(shipments),
        )
        paths = []
        for liquidation_id in _ids(rows):
            write = partial(generate_liquidation_pdf, self.repository, liquidation_id)
            archived = self._attachments('partner_liquidation', liquidation_id, ('PDF_PARTENAIRE',))
            paths += archived or self._create('liquidation', liquidation_id, f'Liquidation {liquidation_id}', write)
        return paths

    def _payments(self, shipments: list[int], invoices: list[int]) -> list[str]:
        rows = self.db.q(
            f"""
            SELECT p.id FROM payments p
             WHERE IFNULL(p.active,1)=1
               AND (p.invoice_id IN ({_marks(invoices)})
                    OR p.id IN (SELECT payment_id FROM client_payment_allocations
                                 WHERE IFNULL(active,1)=1
                                   AND (invoice_id IN ({_marks(invoices)}) OR shipment_id IN ({_marks(shipments)}))))
             ORDER BY IFNULL(p.date,''), p.id
            """, (*invoices, *invoices, *shipments),
        )
        return [path for payment_id in _ids(rows) for path in self._attachments('payment', payment_id, ('RECU_VIREMENT', 'AUTRE'))]

    def _customs(self, shipments: list[int], _invoices: list[int]) -> list[str]:
        paths = []
        for shipment_id in shipments:
            for customs_id in self.repository.customs_ids_for_shipment(shipment_id):
                paths += self._attachments('customs_clearance', customs_id, ('DAU', 'FACTURE_DOUANE', 'RECU', 'AUTRE'))
        return paths

    def _shipments(self, shipments: list[int], _invoices: list[int]) -> list[str]:
        doc_types = self.shipment_doc_types
        return [path for shipment_id in shipments for path in self._attachments('shipment', shipment_id, doc_types or (), only=doc_types is not None)]


# ----------------------------------------------------------------------
# Merging
# ----------------------------------------------------------------------
def _picture_to_pdf(path: str, built: str) -> str:
    """Each picture of the file on its own A4 page, upright or sideways like the picture itself."""
    from PySide6.QtCore import QMarginsF, QRectF, QSize, QSizeF, Qt
    from PySide6.QtGui import QImageReader, QPageLayout, QPageSize, QPainter, QPdfWriter

    reader = QImageReader(path)
    reader.setAutoTransform(True)   # a telephone records how it was held
    pictures = 1 if reader.supportsAnimation() else max(1, reader.imageCount())   # a scanned TIFF has several
    writer, painter = QPdfWriter(built), QPainter()
    writer.setResolution(200)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(10, 10, 10, 10), QPageLayout.Unit.Millimeter)
    try:
        for number in range(pictures):
            reader.jumpToImage(number)
            size = reader.size()
            too_large = max(size.width(), size.height()) > _LONGEST_SIDE
            reader.setScaledSize(size.scaled(QSize(_LONGEST_SIDE, _LONGEST_SIDE), Qt.AspectRatioMode.KeepAspectRatio) if too_large else QSize())
            picture = reader.read()
            if picture.isNull():
                raise ValueError(f'image illisible ({reader.errorString()})')
            wide = picture.width() > picture.height()
            writer.setPageOrientation(QPageLayout.Orientation.Landscape if wide else QPageLayout.Orientation.Portrait)
            if number:
                writer.newPage()
            elif not painter.begin(writer):
                raise OSError(f"impossible d'écrire {built}")
            page = QSizeF(writer.width(), writer.height())
            shown = QSizeF(picture.size()).scaled(page, Qt.AspectRatioMode.KeepAspectRatio)
            corner = ((page.width() - shown.width()) / 2, (page.height() - shown.height()) / 2)
            painter.drawImage(QRectF(*corner, shown.width(), shown.height()), picture)
    finally:
        if painter.isActive():
            painter.end()
    return built


class _MergedPdf:
    def __init__(self, folder: str, warnings: list[str]):
        self.writer, self.folder, self.warnings, self.documents = PdfWriter(), folder, warnings, 0

    def add(self, path: str, title: str) -> None:
        name, before = os.path.basename(path), len(self.writer.pages)
        try:
            self.writer.append(self._reader(path), import_outline=False)
        except Exception as exc:
            for page in range(len(self.writer.pages) - 1, before - 1, -1):   # what was added before the error
                self.writer.remove_page(page)
            self.warnings.append(f'{title} : {name} : {exc}')
        else:
            self.documents += 1

    def _reader(self, path: str) -> PdfReader:
        if not os.path.isfile(path):
            raise FileNotFoundError('fichier introuvable')
        extension = os.path.splitext(path)[1].lower()
        if extension in PICTURES:
            path = _picture_to_pdf(path, os.path.join(self.folder, 'image.pdf'))
        elif extension != '.pdf':
            raise ValueError('ni un PDF ni une image, non ajouté')
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(''):
            raise ValueError('protégé par un mot de passe')
        return reader

    def save(self, requested: str | os.PathLike) -> str:
        built = os.path.join(self.folder, 'dossier.pdf')
        self.writer.write(built)
        return deliver(built, requested)


# ----------------------------------------------------------------------
# Public functions
# ----------------------------------------------------------------------
def combined_mixed_bundle_filename(repository, entries: Sequence[dict[str, Any]]) -> str:
    titles = list(dict.fromkeys(_title(repository.db, entry['kind'], int(entry['id'])) for entry in entries))
    if len(titles) > 2:
        titles = [titles[0], f'{len(titles) - 1} autres']
    return safe_filename(f"Dossier - {' + '.join(titles) or 'Fusion'}") + '.pdf'


def _export(
    repository, entries: Sequence[dict[str, Any]], target: str, one_file: bool,
    groups: Sequence[str], shipment_doc_types: Sequence[str] | None, progress: Callable[[int], bool],
) -> BundleResult:
    result = BundleResult()
    with tempfile.TemporaryDirectory(prefix='oudex_', ignore_cleanup_errors=True) as folder, ExcelSession() as excel:
        documents = _Documents(repository, groups, shipment_doc_types, folder, excel, result)
        merged = _MergedPdf(folder, result.warnings)
        for position, entry in enumerate(entries):
            if not progress(position):
                result.cancelled = True
                return result
            kind, record_id, before = entry['kind'], int(entry['id']), merged.documents
            title = _title(repository.db, kind, record_id)
            for path in documents.paths(kind, record_id):
                merged.add(path, title)
            if merged.documents == before:
                result.warnings.append(f'{title} : aucun document à ajouter')
            elif not one_file:
                name = safe_filename(f'Dossier - {title}')
                result.created.append(merged.save(free_path(Path(target) / f'{name}.pdf')))
                result.documents += merged.documents
                merged = _MergedPdf(folder, result.warnings)
        if one_file and merged.documents:
            result.created.append(merged.save(with_extension(target, '.pdf')))
            result.documents = merged.documents
    return result


def export_mixed_bundle_combined_pdf(
    repository, entries: Sequence[dict[str, Any]], requested: str, *,
    groups: Sequence[str] = GROUPS, shipment_doc_types: Sequence[str] | None = None, progress: Callable[[int], bool] = lambda _done: True,
) -> BundleResult:
    """One PDF for all the entries. Without ``shipment_doc_types`` every shipment paper is added.

    ``progress`` gets the number of finished entries, and returns False to stop.
    """
    return _export(repository, entries, requested, True, groups, shipment_doc_types, progress)


def export_mixed_bundle_folder(
    repository, entries: Sequence[dict[str, Any]], folder: str, *,
    groups: Sequence[str] = GROUPS, shipment_doc_types: Sequence[str] | None = None, progress: Callable[[int], bool] = lambda _done: True,
) -> BundleResult:
    """One PDF per entry. The files of an earlier export are kept."""
    return _export(repository, entries, folder, False, groups, shipment_doc_types, progress)
