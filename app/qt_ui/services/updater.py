from __future__ import annotations

import hashlib
import http.cookiejar
import html as _html
import json
import os
import re
import sqlite3
import shutil
import subprocess
import socket
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode, urljoin

from app.branding import APP_INSTALLER_BASENAME, APP_NAME, user_data_dir
from app.version import APP_VERSION

# The first one holds the real addresses of a company. It is never published, and an update leaves it in place.
LOCAL_MANIFESTS = ('manifest.private.json', 'manifest.json')
GITHUB_LATEST_RELEASE = 'https://api.github.com/repos/{}/releases/latest'
GITHUB_DOWNLOAD = 'https://github.com/{}/releases/download/{}/{}'
UPDATE_CHECK_INTERVAL_SEC = 24 * 3600
# Timeout court pour la vérification du manifest (ne pas bloquer l'UI longtemps)
MANIFEST_TIMEOUT_SEC = 12
ProgressCallback = Callable[[int | None, str], None]
DATA_DB_ONLY_KEYS = ('data_db_only', 'data_without_attachments', 'data_no_attachments', 'data_base_only')
DATA_RECENT_KEYS = ('data_recent_attachments', 'data_recent_files', 'data_last_week_attachments', 'data_weekly_attachments')
RECENT_PACK_KINDS = {'recent', 'recent_attachments', 'attachments_recent'}
DOWNLOAD_FOLDER_PREFIX = 'oudex_update_'
# Tables filled by the user. When they are all empty, no data pack is in use.
OPERATION_TABLES = ('shipments', 'customs_clearances', 'partner_liquidations', 'invoices', 'payments')


def update_manifest_url(base_dir: str | os.PathLike[str]) -> str:
    """Address of the remote manifest, from the local one. Empty: no automatic updates."""
    return str(local_manifest_info(base_dir).get('update_manifest_url') or '').strip()


def github_repository(base_dir: str | os.PathLike[str]) -> str:
    """``account/name`` of the public repository whose releases hold the installers. Empty: not used."""
    name = str(local_manifest_info(base_dir).get('github_repository') or '').strip()
    return name if re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', name) else ''


def _request(url: str, accept: str = '*/*') -> urllib.request.Request:
    if not url.lower().startswith('https://'):
        raise ValueError(f'Adresse refusée, elle doit commencer par https:// : {url}')
    return urllib.request.Request(url, headers={'User-Agent': f'{APP_NAME}-Updater/1.0', 'Accept': accept})


def _extract_drive_file_id(url: str) -> str | None:
    m = re.search(r'id=([A-Za-z0-9_-]{10,})', url or '')
    if m:
        return m.group(1)
    m = re.search(r'/d/([A-Za-z0-9_-]{10,})', url or '')
    if m:
        return m.group(1)
    return None


def version_tuple(v: str):
    parts = []
    for p in (v or '').strip().split('.'):
        m = re.match(r'^(\d+)', p)
        parts.append(int(m.group(1)) if m else 0)
    return tuple(parts)


def _data_version_parts(value: str) -> tuple[int, int, int, int, int] | None:
    raw = str(value or '').strip()
    if not raw:
        return None
    text = re.sub(r'\s+', ' ', raw)
    patterns = (
        r'(?P<y>\d{4})[-./](?P<m>\d{1,2})[-./](?P<d>\d{1,2})\s*[-T ]\s*(?P<h>\d{1,2})\s*[hH:]\s*(?P<mi>\d{2})',
        r'(?P<d>\d{1,2})[-./](?P<m>\d{1,2})[-./](?P<y>\d{4})\s*[-T ]\s*(?P<h>\d{1,2})\s*[hH:]\s*(?P<mi>\d{2})',
        r'(?P<y>\d{4})[-./](?P<m>\d{1,2})[-./](?P<d>\d{1,2})[T ](?P<h>\d{1,2}):(?P<mi>\d{2})(?::\d{2})?',
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        try:
            y = int(match.group('y'))
            m = int(match.group('m'))
            d = int(match.group('d'))
            h = int(match.group('h'))
            mi = int(match.group('mi'))
            if not (1 <= m <= 12 and 1 <= d <= 31 and 0 <= h <= 23 and 0 <= mi <= 59):
                continue
            return (y, m, d, h, mi)
        except Exception:
            continue
    return None


def normalize_data_version(value: str) -> str:
    raw = str(value or '').strip()
    if not raw:
        return ''
    parts = _data_version_parts(raw)
    if not parts:
        return raw
    y, m, d, h, mi = parts
    return f'{y:04d}-{m:02d}-{d:02d}-{h:02d}h{mi:02d}'


def _same_data_version(left: str, right: str) -> bool:
    left_norm = normalize_data_version(left)
    right_norm = normalize_data_version(right)
    if not left_norm and not right_norm:
        return True
    return bool(left_norm) and bool(right_norm) and left_norm == right_norm


def _compare_data_versions(left: str, right: str) -> int:
    left_norm = normalize_data_version(left)
    right_norm = normalize_data_version(right)
    if not left_norm and not right_norm:
        return 0
    if not left_norm:
        return -1
    if not right_norm:
        return 1
    left_parts = _data_version_parts(left_norm)
    right_parts = _data_version_parts(right_norm)
    if left_parts and right_parts:
        if left_parts < right_parts:
            return -1
        if left_parts > right_parts:
            return 1
        return 0
    if left_norm == right_norm:
        return 0
    return 1 if left_norm > right_norm else -1


def _newer_data_version(left: str, right: str) -> str:
    left_norm = normalize_data_version(left)
    right_norm = normalize_data_version(right)
    if not left_norm:
        return right_norm
    if not right_norm:
        return left_norm
    left_parts = _data_version_parts(left_norm)
    right_parts = _data_version_parts(right_norm)
    if left_parts and right_parts:
        return left_norm if left_parts >= right_parts else right_norm
    return left_norm


def _default_pack_filename_for_version(version: str, pack_kind: str) -> str:
    parts = _data_version_parts(version)
    if not parts:
        return ''
    y, m, d, h, mi = parts
    stamp = f'{d:02d}.{m:02d}.{y:04d} - {h:02d}H{mi:02d}'
    kind = (pack_kind or '').strip().lower()
    if kind in {'db_only', 'only', 'base_only'}:
        return f'DB Only - {stamp}.tmpack'
    if kind in {'recent', 'recent_attachments', 'attachments_recent'}:
        return f'DB + pieces 7 jours - {stamp}.tmpack'
    return f'DB - {stamp}.tmpack'


def _default_local_db_path() -> Path:
    return user_data_dir() / 'trade_manager.db'


def _normalize_applied_filename(value: Any) -> str:
    raw = str(value or '').strip()
    if not raw:
        return ''
    try:
        return os.path.basename(raw) or raw
    except Exception:
        return raw


def _local_database_is_empty(db_path: str | os.PathLike[str] | None = None) -> bool:
    """True on a new installation or after a factory reset: nothing entered, nothing imported."""
    path = Path(db_path) if db_path else _default_local_db_path()
    if not path.exists():
        return True
    try:
        conn = sqlite3.connect(str(path))
        try:
            return not any(conn.execute(f'SELECT EXISTS(SELECT 1 FROM {table})').fetchone()[0] for table in OPERATION_TABLES)
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def _load_db_applied_versions(db_path: str | os.PathLike[str] | None = None) -> dict[str, str]:
    path = Path(db_path) if db_path else _default_local_db_path()
    if not path.exists():
        return {}
    keys = (
        'data_version_applied',
        'data_full_version_applied',
        'data_db_only_version_applied',
        'data_recent_version_applied',
        'data_full_filename_applied',
        'data_db_only_filename_applied',
        'data_recent_filename_applied',
    )
    try:
        conn = sqlite3.connect(str(path))
        try:
            rows = conn.execute(
                "SELECT key, value FROM settings WHERE key IN (?,?,?,?,?,?,?)",
                keys,
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return {}
    found = {str(key): normalize_data_version(str(value or '')) for key, value in rows}
    filenames = {str(key): _normalize_applied_filename(value) for key, value in rows}
    return {
        'data_version_applied': found.get('data_version_applied', ''),
        'data_full_version_applied': found.get('data_full_version_applied', ''),
        'data_db_only_version_applied': found.get('data_db_only_version_applied', ''),
        'data_recent_version_applied': found.get('data_recent_version_applied', ''),
        'data_full_filename_applied': filenames.get('data_full_filename_applied', ''),
        'data_db_only_filename_applied': filenames.get('data_db_only_filename_applied', ''),
        'data_recent_filename_applied': filenames.get('data_recent_filename_applied', ''),
    }


def _persist_applied_versions_to_db(
    db: Any,
    *,
    full_version: str = '',
    db_only_version: str = '',
    recent_version: str = '',
    full_filename: str = '',
    db_only_filename: str = '',
    recent_filename: str = '',
) -> None:
    if db is None or not hasattr(db, 'set_setting'):
        return
    if full_version:
        full_value = normalize_data_version(full_version)
        full_name = _normalize_applied_filename(full_filename)
        db.set_setting('data_version_applied', full_value)
        db.set_setting('data_full_version_applied', full_value)
        db.set_setting('data_db_only_version_applied', full_value)
        db.set_setting('data_recent_version_applied', full_value)
        if full_name:
            db.set_setting('data_full_filename_applied', full_name)
            db.set_setting('data_db_only_filename_applied', full_name)
            db.set_setting('data_recent_filename_applied', full_name)
        return
    if db_only_version:
        db_only_value = normalize_data_version(db_only_version)
        db_only_name = _normalize_applied_filename(db_only_filename)
        db.set_setting('data_version_applied', db_only_value)
        db.set_setting('data_db_only_version_applied', db_only_value)
        if db_only_name:
            db.set_setting('data_db_only_filename_applied', db_only_name)
    if recent_version:
        recent_value = normalize_data_version(recent_version)
        recent_name = _normalize_applied_filename(recent_filename)
        db.set_setting('data_version_applied', recent_value)
        db.set_setting('data_recent_version_applied', recent_value)
        if recent_name:
            db.set_setting('data_recent_filename_applied', recent_name)


def _normalized_thumbprint(value: Any) -> str:
    return re.sub(r'[^A-Fa-f0-9]', '', str(value or '')).upper()


def verify_executable_signature(path: str, app_info: dict[str, Any]) -> None:
    require_signature = bool(app_info.get('require_signature') or app_info.get('signature_required'))
    expected_subject = str(app_info.get('signer_subject_contains') or app_info.get('signature_subject_contains') or '').strip()
    expected_thumbprint = _normalized_thumbprint(app_info.get('signer_thumbprint') or app_info.get('signature_thumbprint'))

    if not (require_signature or expected_subject or expected_thumbprint):
        return
    if os.name != 'nt':
        raise ValueError('La vérification de signature Authenticode nécessite Windows.')

    shell = shutil.which('powershell') or shutil.which('pwsh')
    if not shell:
        raise ValueError('PowerShell est requis pour vérifier la signature de l’installateur.')

    script = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "$sig = Get-AuthenticodeSignature -LiteralPath $env:OUDEX_SIGNED_FILE; "
        "$cert = $sig.SignerCertificate; "
        "$obj = [pscustomobject]@{ "
        "Status = [string]$sig.Status; "
        "StatusMessage = [string]$sig.StatusMessage; "
        "Subject = if ($cert) { [string]$cert.Subject } else { '' }; "
        "Thumbprint = if ($cert) { [string]$cert.Thumbprint } else { '' } }; "
        "$obj | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            [shell, '-NoProfile', '-NonInteractive', '-Command', script],
            capture_output=True,
            encoding='utf-8',
            errors='replace',
            timeout=60,
            check=False,
            env={**os.environ, 'OUDEX_SIGNED_FILE': str(path)},
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except Exception as exc:
        raise ValueError(f'Impossible de vérifier la signature Authenticode : {exc}') from exc

    raw = str(proc.stdout or '').strip()
    if proc.returncode != 0 or not raw:
        details = str(proc.stderr or '').strip() or 'PowerShell n’a pas renvoyé de résultat.'
        raise ValueError(f'Échec de la vérification de signature : {details}')

    try:
        data = json.loads(raw)
    except Exception as exc:
        raise ValueError('Réponse PowerShell invalide pendant la vérification de signature.') from exc

    status = str(data.get('Status') or '').strip()
    subject = str(data.get('Subject') or '').strip()
    thumbprint = _normalized_thumbprint(data.get('Thumbprint'))

    if status.lower() != 'valid':
        message = str(data.get('StatusMessage') or status or 'signature invalide').strip()
        raise ValueError(f'Signature Authenticode invalide : {message}')
    if expected_subject and expected_subject.lower() not in subject.lower():
        raise ValueError('Le signataire de l’installateur ne correspond pas au sujet attendu.')
    if expected_thumbprint and thumbprint != expected_thumbprint:
        raise ValueError('Le signataire de l’installateur ne correspond pas à l’empreinte attendue.')


def _pack_manifest_from_file(pack_path: str | os.PathLike[str]) -> dict[str, Any]:
    path = str(pack_path or '')
    lower = path.lower()
    try:
        with open(path, 'rb') as f:
            head = f.read(4)
    except Exception:
        head = b''
    if not (lower.endswith('.zip') or lower.endswith('.tmpack') or lower.endswith('.mpack') or head.startswith(b'PK')):
        return {}
    try:
        with zipfile.ZipFile(path, 'r') as archive:
            if 'manifest.json' not in archive.namelist():
                return {}
            raw = archive.read('manifest.json')
    except Exception:
        return {}
    try:
        manifest = json.loads(raw.decode('utf-8', errors='replace'))
    except Exception:
        return {}
    return manifest if isinstance(manifest, dict) else {}


def detect_imported_data_version(db: Any, imported_path: str, *, preserve_attachments: bool | None = None, pack_kind: str | None = None) -> str:
    manifest = _pack_manifest_from_file(imported_path)
    db_full = ''
    db_db_only = ''
    db_recent = ''
    db_generic = ''
    if db is not None and hasattr(db, 'get_setting'):
        try:
            db_full = normalize_data_version(str(db.get_setting('data_full_version_applied', '') or ''))
            db_db_only = normalize_data_version(str(db.get_setting('data_db_only_version_applied', '') or ''))
            db_recent = normalize_data_version(str(db.get_setting('data_recent_version_applied', '') or ''))
            db_generic = normalize_data_version(str(db.get_setting('data_version_applied', '') or ''))
        except Exception:
            db_full = db_db_only = db_recent = db_generic = ''
    normalized_kind = (pack_kind or str(manifest.get('pack_kind') or '')).strip().lower()
    if preserve_attachments is None:
        preserve_attachments = normalized_kind == 'db_only'
    candidates: list[str] = []
    if normalized_kind in RECENT_PACK_KINDS:
        candidates.extend([
            manifest.get('data_recent_attachments_version'),
            manifest.get('data_version'),
            manifest.get('version'),
            db_recent,
            db_generic,
            db_full,
            db_db_only,
        ])
    elif preserve_attachments:
        candidates.extend([
            manifest.get('data_db_only_version'),
            manifest.get('data_version'),
            manifest.get('version'),
            db_db_only,
            db_generic,
            db_full,
        ])
    else:
        candidates.extend([
            manifest.get('data_full_version'),
            manifest.get('data_version'),
            manifest.get('version'),
            db_full,
            db_generic,
            db_db_only,
        ])
    candidates.extend([
        manifest.get('display_version'),
        manifest.get('created_at'),
        os.path.basename(str(imported_path or '')),
    ])
    for candidate in candidates:
        normalized = normalize_data_version(str(candidate or ''))
        if normalized:
            return normalized
    return ''


def sync_imported_data_version(db: Any, imported_path: str, *, preserve_attachments: bool | None = None, pack_kind: str | None = None) -> str:
    """Record the version of an imported file. Without details, its own manifest tells its kind."""
    if pack_kind is None and not preserve_attachments:
        pack_kind = str(_pack_manifest_from_file(imported_path).get('pack_kind') or '').strip().lower() or None
        preserve_attachments = pack_kind == 'db_only'
    version = detect_imported_data_version(db, imported_path, preserve_attachments=preserve_attachments, pack_kind=pack_kind)
    if not version:
        return ''
    record_data_version_applied(
        db,
        version,
        preserve_attachments=preserve_attachments,
        pack_kind=pack_kind,
        filename=_normalize_applied_filename(imported_path),
    )
    return version


def record_data_version_applied(
    db: Any,
    version: str,
    *,
    preserve_attachments: bool | None = None,
    pack_kind: str | None = None,
    filename: str = '',
) -> str:
    normalized = normalize_data_version(version)
    if not normalized:
        return ''
    normalized_filename = _normalize_applied_filename(filename)
    normalized_kind = (pack_kind or '').strip().lower()
    if normalized_kind in RECENT_PACK_KINDS:
        state = load_update_state()
        state['data_version_applied'] = normalized
        state['data_recent_version_applied'] = normalized
        if normalized_filename:
            state['data_recent_filename_applied'] = normalized_filename
        state['last_check'] = int(time.time())
        save_update_state(state)
        _persist_applied_versions_to_db(db, recent_version=normalized, recent_filename=normalized_filename)
    elif preserve_attachments:
        mark_data_db_only_version_applied(normalized, filename=normalized_filename)
        _persist_applied_versions_to_db(db, db_only_version=normalized, db_only_filename=normalized_filename)
    else:
        mark_data_full_version_applied(normalized, filename=normalized_filename)
        _persist_applied_versions_to_db(db, full_version=normalized, full_filename=normalized_filename)
    return normalized


def drive_direct_url(file_id: str) -> str:
    return f"https://drive.google.com/uc?export=download&id={file_id}"


def manifest_data_db_only_info(manifest: dict[str, Any] | None) -> dict[str, Any]:
    manifest = manifest or {}
    for key in DATA_DB_ONLY_KEYS:
        info = manifest.get(key) or {}
        if info:
            return info
    return {}


def manifest_data_recent_info(manifest: dict[str, Any] | None) -> dict[str, Any]:
    manifest = manifest or {}
    for key in DATA_RECENT_KEYS:
        info = manifest.get(key) or {}
        if info:
            return info
    return {}


def _looks_placeholder(file_id: str) -> bool:
    value = (file_id or '').strip().upper()
    return value.startswith('PUT_') and value.endswith('_HERE')


def is_configured(info: dict[str, Any] | None) -> bool:
    """Whether an entry of the manifest leads to a file: an https address, or a file of Google Drive."""
    info = info or {}
    file_id = str(info.get('drive_file_id') or '').strip()
    return bool(str(info.get('url') or '').strip() or (file_id and not _looks_placeholder(file_id)))


def _configured_download_info(info: dict[str, Any] | None) -> dict[str, Any]:
    return dict(info) if info and is_configured(info) else {}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest().lower()


def _emit_progress(progress: ProgressCallback | None, percent: int | None, message: str) -> None:
    if progress is not None:
        progress(percent, message)


def fetch_json(url: str, timeout: int = MANIFEST_TIMEOUT_SEC) -> dict[str, Any]:
    """Fetch JSON from URL. Uses direct HTTP for non-Drive URLs. Short timeout."""
    drive_id = _extract_drive_file_id(url)
    accept = 'application/json, text/plain, */*'

    if drive_id:
        # Try direct fetch first (avoids redirect loop)
        direct = f"https://drive.usercontent.google.com/download?id={drive_id}&export=download&confirm=t"
        last_json_error: Exception | None = None
        last_network_error: Exception | None = None
        for try_url in [direct, url]:
            try:
                with urllib.request.urlopen(_request(try_url, accept), timeout=timeout) as resp:
                    raw = resp.read()
                    text = raw.decode('utf-8-sig', errors='replace').strip()
                    # Skip HTML responses
                    if text.startswith('<') or '<html' in text[:200].lower():
                        continue
                    return json.loads(text, strict=False)
            except json.JSONDecodeError as e:
                last_json_error = e
                continue
            except UnicodeDecodeError as e:
                last_json_error = e
                continue
            except (socket.timeout, OSError, urllib.error.URLError) as e:
                last_network_error = e
                continue
        if last_network_error is not None and last_json_error is None:
            raise TimeoutError(f'Impossible de joindre le serveur de mises à jour ({last_network_error}). Vérifiez votre connexion.') from last_network_error
        if last_json_error is not None:
            raise ValueError(
                f"Le manifest de mise à jour contient un JSON invalide ({last_json_error}). "
                "Vérifiez le fichier manifest.json sur Google Drive."
            ) from last_json_error
        raise ValueError('Le manifest de mise à jour est inaccessible (réponse HTML ou vide). Vérifiez le partage Google Drive.')
    else:
        try:
            with urllib.request.urlopen(_request(url, accept), timeout=timeout) as resp:
                text = resp.read().decode('utf-8-sig', errors='replace').strip()
            return json.loads(text, strict=False)
        except (socket.timeout, OSError, urllib.error.URLError) as e:
            raise TimeoutError(f'Impossible de joindre le serveur ({e}).') from e


def github_program_info(repository: str, timeout: int = MANIFEST_TIMEOUT_SEC) -> dict[str, Any]:
    """The last release published on GitHub, written like the ``app`` part of the manifest.

    Empty when nothing is published yet, or when the release has no installer with a SHA-256 to check it.
    """
    try:
        with urllib.request.urlopen(_request(GITHUB_LATEST_RELEASE.format(repository), 'application/vnd.github+json'), timeout=timeout) as answer:
            release = json.loads(answer.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:   # no such repository, or no release
            return {}
        raise TimeoutError(f'GitHub ne répond pas pour le moment (erreur {exc.code}). Réessayez plus tard.') from exc
    except OSError as exc:
        raise TimeoutError(f'Impossible de joindre GitHub ({exc}).') from exc
    tag = str(release.get('tag_name') or '')
    version = tag.removeprefix('v')
    name = f'{APP_INSTALLER_BASENAME}_{version}.exe'
    installer = next((asset for asset in release.get('assets') or [] if asset.get('name') == name), {})
    digest = str(installer.get('digest') or '')
    if not re.fullmatch(r'\d+(\.\d+)+', version) or not digest.startswith('sha256:'):
        return {}
    return {
        'version': version,
        'filename': name,
        'url': GITHUB_DOWNLOAD.format(repository, tag, name),
        'sha256': digest.removeprefix('sha256:'),
        'notes': str(release.get('name') or '').strip(),
    }


def _remote_offers(base_dir: str | os.PathLike[str]) -> tuple[dict[str, Any], Exception | None]:
    """The update manifest, with the program published on GitHub when it is a newer one.

    The second value is the error of a source that did not answer.
    """
    url, repository = update_manifest_url(base_dir), github_repository(base_dir)
    manifest: dict[str, Any] = {}
    problem: Exception | None = None
    if url:
        try:
            manifest = fetch_json(url, timeout=MANIFEST_TIMEOUT_SEC)
        except (OSError, ValueError) as exc:
            problem = exc
    if repository:
        try:
            released = github_program_info(repository)
        except (OSError, ValueError) as exc:
            problem = problem or exc
        else:
            offered = _configured_download_info(manifest.get('app'))
            if released and version_tuple(released['version']) > version_tuple(str(offered.get('version') or '')):
                manifest = {**manifest, 'app': released}
    return manifest, problem


def update_state_path() -> Path:
    base = user_data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / 'update_state.json'


def load_update_state() -> dict[str, Any]:
    p = update_state_path()
    try:
        state = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        state = {}
    if not isinstance(state, dict):
        state = {}
    state.setdefault('last_check', 0)
    state.setdefault('data_version_applied', '')
    state.setdefault('data_full_version_applied', '')
    state.setdefault('data_db_only_version_applied', '')
    state.setdefault('data_recent_version_applied', '')
    state.setdefault('data_full_filename_applied', '')
    state.setdefault('data_db_only_filename_applied', '')
    state.setdefault('data_recent_filename_applied', '')
    return state


def save_update_state(state: dict[str, Any]) -> None:
    """Replace the state file in one step: it is never left half-written."""
    path = update_state_path()
    temp_path = path.with_name(f'{path.name}.{os.getpid()}.tmp')
    try:
        temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def local_manifest_info(base_dir: str | os.PathLike[str]) -> dict[str, Any]:
    path = next((path for name in LOCAL_MANIFESTS if (path := Path(base_dir) / name).exists()), None)
    if path is None:
        return {}
    try:
        manifest = json.loads(path.read_text(encoding='utf-8-sig'), strict=False)
    except Exception:
        return {}
    return manifest if isinstance(manifest, dict) else {}


def effective_local_versions(base_dir: str | os.PathLike[str]) -> dict[str, str]:
    state = load_update_state()
    manifest = local_manifest_info(base_dir)
    manifest_app_v = (((manifest.get('app') or {}).get('version')) or '').strip()
    local_app_v = (APP_VERSION or '').strip() or manifest_app_v
    db_versions = _load_db_applied_versions()
    if _local_database_is_empty() and not any(db_versions.values()):
        # Nothing to lose: every data pack can be offered. A database emptied for a new season still
        # says which packs it had: offering them again would bring the old season back.
        return {
            'app_version': local_app_v,
            **dict.fromkeys(
                ('data_version', 'data_full_version', 'data_db_only_version', 'data_recent_version',
                 'data_full_filename', 'data_db_only_filename', 'data_recent_filename'), ''),
        }
    manifest_data_v = normalize_data_version(((manifest.get('data') or {}).get('version')) or '')
    manifest_data_db_only_v = normalize_data_version((manifest_data_db_only_info(manifest).get('version')) or '')
    manifest_data_recent_v = normalize_data_version((manifest_data_recent_info(manifest).get('version')) or '')
    legacy_data_v = normalize_data_version(state.get('data_version_applied') or '')
    data_full_state_v = normalize_data_version(state.get('data_full_version_applied') or '')
    data_db_only_state_v = normalize_data_version(state.get('data_db_only_version_applied') or '')
    data_recent_state_v = normalize_data_version(state.get('data_recent_version_applied') or '')
    db_legacy_data_v = db_versions.get('data_version_applied', '')
    db_full_state_v = db_versions.get('data_full_version_applied', '')
    db_db_only_state_v = db_versions.get('data_db_only_version_applied', '')
    db_recent_state_v = db_versions.get('data_recent_version_applied', '')
    state_full_filename = _normalize_applied_filename(state.get('data_full_filename_applied') or '')
    state_db_only_filename = _normalize_applied_filename(state.get('data_db_only_filename_applied') or '')
    state_recent_filename = _normalize_applied_filename(state.get('data_recent_filename_applied') or '')
    db_full_filename = _normalize_applied_filename(db_versions.get('data_full_filename_applied', ''))
    db_db_only_filename = _normalize_applied_filename(db_versions.get('data_db_only_filename_applied', ''))
    db_recent_filename = _normalize_applied_filename(db_versions.get('data_recent_filename_applied', ''))
    has_specific_data_state = bool(data_full_state_v or data_db_only_state_v)

    local_data_full_v = _newer_data_version(
        data_full_state_v,
        db_full_state_v or ('' if has_specific_data_state else (db_legacy_data_v or legacy_data_v)) or manifest_data_v,
    )
    if not local_data_full_v:
        local_data_full_v = manifest_data_v
    local_data_db_only_v = _newer_data_version(
        data_db_only_state_v,
        db_db_only_state_v or local_data_full_v or manifest_data_db_only_v or manifest_data_v,
    )
    if not local_data_db_only_v:
        local_data_db_only_v = local_data_full_v or manifest_data_db_only_v or manifest_data_v
    local_data_recent_v = _newer_data_version(
        data_recent_state_v,
        db_recent_state_v or local_data_full_v or manifest_data_recent_v or manifest_data_v,
    )
    if not local_data_recent_v:
        local_data_recent_v = local_data_full_v or manifest_data_recent_v or manifest_data_v

    return {
        'app_version': local_app_v,
        'data_version': local_data_db_only_v,
        'data_full_version': local_data_full_v,
        'data_db_only_version': local_data_db_only_v,
        'data_recent_version': local_data_recent_v,
        'data_full_filename': state_full_filename or db_full_filename or _default_pack_filename_for_version(local_data_full_v, 'full'),
        'data_db_only_filename': state_db_only_filename or db_db_only_filename or _default_pack_filename_for_version(local_data_db_only_v, 'db_only'),
        'data_recent_filename': state_recent_filename or db_recent_filename or _default_pack_filename_for_version(local_data_recent_v, 'recent'),
    }


def check_updates(base_dir: str | os.PathLike[str], manual: bool = True) -> dict[str, Any]:
    state = load_update_state()
    now = int(time.time())
    if not manual:
        last = int(state.get('last_check', 0) or 0)
        if now - last < UPDATE_CHECK_INTERVAL_SEC:
            return {'status': 'too_soon'}
    repository = github_repository(base_dir)
    if not (update_manifest_url(base_dir) or repository):
        return {'status': 'not_configured', 'manifest': {}}

    manifest, problem = _remote_offers(base_dir)
    if problem is None:
        state['last_check'] = now
        save_update_state(state)

    app_info = _configured_download_info(manifest.get('app') or {})
    data_info = _configured_download_info(manifest.get('data') or {})
    data_db_only_info = _configured_download_info(manifest_data_db_only_info(manifest))
    data_recent_info = _configured_download_info(manifest_data_recent_info(manifest))

    if not (app_info or data_info or data_db_only_info or data_recent_info or repository or problem):
        return {'status': 'not_configured', 'manifest': manifest}

    local = effective_local_versions(base_dir)
    local_app_v = local['app_version']
    applied_data_v_full = local.get('data_full_version', '')
    applied_data_v_db_only = local.get('data_db_only_version', '')
    applied_data_v_recent = local.get('data_recent_version', '')
    applied_data_v_any = _newer_data_version(_newer_data_version(applied_data_v_full, applied_data_v_db_only), applied_data_v_recent)
    latest_app_v = (app_info.get('version') or '').strip()
    latest_data_v_full = normalize_data_version((data_info.get('version') or '').strip())
    latest_data_v_db_only = normalize_data_version((data_db_only_info.get('version') or '').strip())
    latest_data_v_recent = normalize_data_version((data_recent_info.get('version') or '').strip())

    try:
        app_update = bool(latest_app_v) and version_tuple(latest_app_v) > version_tuple(local_app_v)
    except Exception:
        app_update = False
    data_update_full = bool(
        latest_data_v_full
        and _compare_data_versions(latest_data_v_full, applied_data_v_any) >= 0
        and not _same_data_version(latest_data_v_full, applied_data_v_full)
    )
    data_update_db_only = bool(
        latest_data_v_db_only
        and _compare_data_versions(latest_data_v_db_only, applied_data_v_any) >= 0
        and not _same_data_version(latest_data_v_db_only, applied_data_v_db_only)
    )
    data_update_recent = bool(
        latest_data_v_recent
        and _compare_data_versions(latest_data_v_recent, applied_data_v_any) >= 0
        and not _same_data_version(latest_data_v_recent, applied_data_v_recent)
    )
    data_update = data_update_full or data_update_db_only or data_update_recent

    latest_data_v = latest_data_v_full or latest_data_v_db_only
    latest_data_display = latest_data_v
    if latest_data_v_full and latest_data_v_db_only and latest_data_v_full != latest_data_v_db_only:
        latest_data_display = f"{latest_data_v_full} | DB only: {latest_data_v_db_only}"

    status = 'updates' if (app_update or data_update) else 'up_to_date'
    if problem is not None and status == 'up_to_date':
        raise problem   # "up to date" would not be certain
    return {
        'status': status,
        'manifest': manifest,
        'local_app_version': local_app_v,
        'local_data_version': applied_data_v_db_only,
        'local_data_version_full': applied_data_v_full,
        'local_data_version_db_only': applied_data_v_db_only,
        'local_data_version_recent': applied_data_v_recent,
        'latest_app_version': latest_app_v,
        'latest_data_version': latest_data_display,
        'latest_data_version_full': latest_data_v_full,
        'latest_data_version_db_only': latest_data_v_db_only,
        'latest_data_version_recent': latest_data_v_recent,
        'app_update': app_update,
        'data_update': data_update,
        'data_update_full': data_update_full,
        'data_update_db_only': data_update_db_only,
        'data_update_recent': data_update_recent,
    }


def _extract_download_url(html_text: str, file_id: str, current_url: str) -> str | None:
    s = html_text
    mform = re.search(r'(<form[^>]*id="download-form"[^>]*>.*?</form>)', s, flags=re.S | re.I)
    if mform:
        block = mform.group(1)
        ma = re.search(r'action="([^"]+)"', block, flags=re.I)
        action = _html.unescape(ma.group(1)) if ma else None
        if action:
            params = {}
            for name, val in re.findall(r'name="([^"]+)"\s+value="([^"]*)"', block, flags=re.I):
                params[_html.unescape(name)] = _html.unescape(val)
            if params.get('id') and params.get('export'):
                qs = urlencode(params)
                sep = '&' if ('?' in action) else '?'
                return action + sep + qs
    m = re.search(r'https://drive\.usercontent\.google\.com/download\?[^"\']+', s)
    if m:
        return _html.unescape(m.group(0)).replace('&amp;', '&')
    m = re.search(r'https://drive\.google\.com/uc\?export=download[^"\']+', s)
    if m:
        return _html.unescape(m.group(0)).replace('&amp;', '&')
    m = re.search(r'href="(/uc\?export=download[^\"]+)"', s)
    if m:
        return urljoin('https://drive.google.com', _html.unescape(m.group(1)).replace('&amp;', '&'))
    m = re.search(r'confirm=([0-9A-Za-z_\-]+)', s)
    if m:
        token = m.group(1)
        return f'https://drive.google.com/uc?export=download&confirm={token}&id={file_id}'
    return None


def _save_answer(
    resp: Any,
    dest_path: str,
    prefix: bytes,
    *,
    progress: ProgressCallback | None,
    progress_start: int,
    progress_end: int,
    progress_message: str,
) -> str:
    """Write what the server sends, as it arrives. `prefix` is what was already read."""
    try:
        total_bytes = int(resp.headers.get('Content-Length') or 0)
    except ValueError:
        total_bytes = 0
    os.makedirs(os.path.dirname(dest_path) or '.', exist_ok=True)
    with open(dest_path, 'wb') as f:
        downloaded = 0
        if prefix:
            f.write(prefix)
            downloaded = len(prefix)
        last_emit = 0.0
        if total_bytes > 0:
            span = max(1, int(progress_end) - int(progress_start))
            pct = int(progress_start) + int(min(downloaded, total_bytes) * span / max(total_bytes, 1))
            _emit_progress(progress, min(int(progress_end), pct), progress_message)
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
            downloaded += len(chunk)
            now = time.monotonic()
            if (now - last_emit) < 0.12 and downloaded != total_bytes:
                continue
            last_emit = now
            if total_bytes <= 0:
                _emit_progress(progress, None, progress_message)
                continue
            span = max(1, int(progress_end) - int(progress_start))
            pct = int(progress_start) + int(min(downloaded, total_bytes) * span / max(total_bytes, 1))
            _emit_progress(progress, min(int(progress_end), pct), progress_message)
    if total_bytes > 0 and downloaded < total_bytes:
        raise ValueError('Téléchargement interrompu : le fichier reçu est incomplet. Réessayez.')
    _emit_progress(progress, int(progress_end), progress_message)
    return dest_path


def download_file(
    url: str,
    dest_path: str,
    *,
    progress: ProgressCallback | None = None,
    progress_start: int = 0,
    progress_end: int = 100,
    progress_message: str = '',
) -> str:
    """The file at an https address."""
    _emit_progress(progress, None, progress_message)
    with urllib.request.urlopen(_request(url), timeout=120) as resp:
        if 'text/html' in (resp.headers.get('Content-Type') or '').lower():
            raise ValueError('Le téléchargement a renvoyé une page HTML.')
        return _save_answer(
            resp, dest_path, b'',
            progress=progress, progress_start=progress_start, progress_end=progress_end, progress_message=progress_message,
        )


def download_drive_file(
    file_id: str,
    dest_path: str,
    *,
    progress: ProgressCallback | None = None,
    progress_start: int = 0,
    progress_end: int = 100,
    progress_message: str = '',
) -> str:
    base_url = drive_direct_url(file_id)
    ua = {"User-Agent": f"{APP_NAME}-Updater/1.0"}
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    progress_message = str(progress_message or '').strip()

    def _open(url: str):
        headers = dict(ua)
        headers['Referer'] = base_url
        req = urllib.request.Request(url, headers=headers)
        return opener.open(req, timeout=120)

    url = base_url
    for _ in range(4):
        _emit_progress(progress, None, progress_message)
        with _open(url) as resp:
            ctype = (resp.headers.get('Content-Type') or '').lower()
            prefix = resp.read(256 * 1024)
            low = prefix.lower()
            is_html = ('text/html' in ctype) or (b'<html' in low) or (b'<!doctype html' in low)
            if is_html:
                html = prefix + (resp.read() or b'')
                s = html.decode('utf-8', 'ignore')
                sl = s.lower()
                if 'quota' in sl and 'exceeded' in sl:
                    raise ValueError('Téléchargement impossible: quota Google Drive dépassé.')
                dl = _extract_download_url(s, file_id, url)
                if dl and dl != url:
                    url = dl
                    continue
                token = None
                for c in cj:
                    try:
                        if (c.name or '').startswith('download_warning') and c.value:
                            token = c.value
                            break
                    except Exception:
                        pass
                if token and ('confirm=' not in url):
                    url = f'https://drive.google.com/uc?export=download&confirm={token}&id={file_id}'
                    continue
                raise ValueError('Le téléchargement a renvoyé une page HTML (Google Drive).')
            return _save_answer(
                resp, dest_path, prefix,
                progress=progress, progress_start=progress_start, progress_end=progress_end, progress_message=progress_message,
            )
    raise ValueError('Téléchargement Google Drive impossible après 4 tentatives.')


def _download(info: dict[str, Any], dest_path: str, **reporting: Any) -> str:
    if not is_configured(info):
        raise ValueError('Aucune adresse de téléchargement dans le manifest.')
    url = str(info.get('url') or '').strip()
    if url:
        return download_file(url, dest_path, **reporting)
    return download_drive_file(str(info['drive_file_id']).strip(), dest_path, **reporting)


def _download_path(filename: Any, default: str) -> str:
    """A path for `filename` in a new private folder. Only its last part is used."""
    root = Path(tempfile.gettempdir())
    for old in root.glob(f'{DOWNLOAD_FOLDER_PREFIX}*'):
        try:
            if time.time() - old.stat().st_mtime > 24 * 3600:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', str(filename or '').replace('\\', '/').rsplit('/', 1)[-1]).strip(' .')
    return os.path.join(tempfile.mkdtemp(prefix=DOWNLOAD_FOLDER_PREFIX), name or default)


def discard_download(path: str) -> None:
    """Delete a downloaded file and the private folder made for it."""
    folder = Path(path).parent
    if folder.name.startswith(DOWNLOAD_FOLDER_PREFIX):
        shutil.rmtree(folder, ignore_errors=True)


def download_data_package(
    data_info: dict[str, Any],
    *,
    progress: ProgressCallback | None = None,
    progress_message: str = '',
    verify_message: str = '',
) -> str:
    tmp_path = _download_path(data_info.get('filename'), 'latest.mpack')
    try:
        _download(
            data_info,
            tmp_path,
            progress=progress,
            progress_start=0,
            progress_end=72,
            progress_message=progress_message,
        )
        _emit_progress(progress, 80, verify_message or progress_message)
        _check_sha256(tmp_path, data_info)
        _emit_progress(progress, 84, verify_message or progress_message)
    except BaseException:
        discard_download(tmp_path)
        raise
    return tmp_path


def _check_sha256(path: str, info: dict[str, Any]) -> None:
    expected = (info.get('sha256') or '').strip().lower()
    if expected and sha256_file(path) != expected:
        raise ValueError('Le fichier téléchargé est corrompu (SHA256 différent).')


def prepare_program_update(
    app_info: dict[str, Any],
    *,
    progress: ProgressCallback | None = None,
    progress_message: str = '',
    verify_message: str = '',
) -> str:
    default_name = f"{APP_INSTALLER_BASENAME}_{app_info.get('version', '')}.exe"
    fname = str(app_info.get('filename') or default_name).strip()
    if not fname.lower().endswith('.exe'):
        fname += '.exe'
    tmp_path = _download_path(fname, f'{APP_INSTALLER_BASENAME}.exe')
    try:
        _download(
            app_info,
            tmp_path,
            progress=progress,
            progress_start=0,
            progress_end=88,
            progress_message=progress_message,
        )
        _emit_progress(progress, 94, verify_message or progress_message)
        with open(tmp_path, 'rb') as f:
            sig = f.read(2)
        if sig != b'MZ':
            raise ValueError('Le fichier téléchargé ne ressemble pas à un .exe valide.')
        _check_sha256(tmp_path, app_info)
        verify_executable_signature(tmp_path, app_info)
        _emit_progress(progress, 100, verify_message or progress_message)
    except BaseException:
        discard_download(tmp_path)
        raise
    return tmp_path


def mark_data_full_version_applied(version: str, *, filename: str = '') -> None:
    state = load_update_state()
    applied = normalize_data_version(version)
    applied_filename = _normalize_applied_filename(filename)
    state['data_version_applied'] = applied
    state['data_full_version_applied'] = applied
    state['data_db_only_version_applied'] = applied
    state['data_recent_version_applied'] = applied
    if applied_filename:
        state['data_full_filename_applied'] = applied_filename
        state['data_db_only_filename_applied'] = applied_filename
        state['data_recent_filename_applied'] = applied_filename
    state['last_check'] = int(time.time())
    save_update_state(state)


def mark_data_db_only_version_applied(version: str, *, filename: str = '') -> None:
    state = load_update_state()
    applied = normalize_data_version(version)
    applied_filename = _normalize_applied_filename(filename)
    state['data_version_applied'] = applied
    state['data_db_only_version_applied'] = applied
    if applied_filename:
        state['data_db_only_filename_applied'] = applied_filename
    state['last_check'] = int(time.time())
    save_update_state(state)
