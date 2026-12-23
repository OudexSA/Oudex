from __future__ import annotations

import hashlib
import json
import socket
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.branding import APP_NAME
from app.logger import get_logger, log_exception
from app.version import APP_VERSION

from . import updater

_REMOTE_CONFIG_CACHE: dict[str, Any] = {'loaded_at': 0.0, 'config': None}
_PENDING_FLUSH_LOCK = threading.Lock()
_STATE_LOCK = threading.RLock()
_POST_TIMEOUT_SECONDS = 25
_MAX_PENDING_EVENTS = 200


def _t(key: str, default: str, **kwargs: Any) -> str:
    try:
        from ..i18n import tr as _ui_tr
        return _ui_tr(key, default=default, **kwargs)
    except Exception:
        try:
            return default.format(**kwargs)
        except Exception:
            return default


def telemetry_state_path() -> Path:
    return updater.update_state_path().with_name('telemetry_state.json')


def telemetry_override_path(base_dir: str | Path) -> Path:
    """Return the writable per-user telemetry opt-in/out path.

    `base_dir` points to the application folder. In installed builds that folder
    can be under Program Files or PyInstaller's internal directory, so user
    choices must live next to the other per-user state files in AppData.
    """
    return updater.update_state_path().with_name('telemetry_settings.json')


def _legacy_telemetry_override_path(base_dir: str | Path) -> Path:
    return Path(base_dir) / 'telemetry_settings.json'


def load_telemetry_override(base_dir: str | Path) -> dict[str, Any]:
    paths = [telemetry_override_path(base_dir)]
    legacy_path = _legacy_telemetry_override_path(base_dir)
    if legacy_path != paths[0]:
        paths.append(legacy_path)
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            continue
        if isinstance(data, dict):
            return data
    return {}


def local_telemetry_enabled(base_dir: str | Path) -> bool | None:
    data = load_telemetry_override(base_dir)
    value = data.get('enabled')
    return value if isinstance(value, bool) else None


def set_local_telemetry_enabled(base_dir: str | Path, enabled: bool) -> None:
    path = telemetry_override_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'enabled': bool(enabled)}, ensure_ascii=False, indent=2), encoding='utf-8')
    if not enabled:
        clear_pending_events()


def clear_pending_events() -> None:
    with _STATE_LOCK:
        state = load_telemetry_state()
        state['pending_events'] = []
        save_telemetry_state(state)


def load_telemetry_state() -> dict[str, Any]:
    path = telemetry_state_path()
    with _STATE_LOCK:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault('device_id', '')
    data.setdefault('last_event_at', 0)
    data.setdefault('pending_events', [])
    data.setdefault('last_error', '')
    data.setdefault('last_error_at', 0)
    return data


def save_telemetry_state(state: dict[str, Any]) -> None:
    path = telemetry_state_path()
    with _STATE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f'{path.name}.{uuid.uuid4().hex}.tmp')
        try:
            temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def _record_send_failure(context: str, exc: BaseException | str) -> None:
    message = str(exc or '').strip() or 'unknown telemetry send failure'
    try:
        with _STATE_LOCK:
            state = load_telemetry_state()
            state['last_error'] = f'{context}: {message}'[:1000]
            state['last_error_at'] = int(time.time())
            save_telemetry_state(state)
    except Exception:
        pass
    try:
        if isinstance(exc, BaseException):
            log_exception(f'Telemetry send failed ({context})', exc)
        else:
            get_logger().warning('Telemetry send failed (%s): %s', context, message)
    except Exception:
        pass


def device_id() -> str:
    with _STATE_LOCK:
        state = load_telemetry_state()
        value = str(state.get('device_id') or '').strip()
        if value:
            return value
        value = uuid.uuid4().hex
        state['device_id'] = value
        save_telemetry_state(state)
        return value


def _telemetry_config_from_manifest(manifest: dict[str, Any] | None) -> dict[str, Any]:
    manifest = manifest or {}
    info = dict(manifest.get('telemetry') or {})
    webhook_url = str(info.get('webhook_url') or '').strip()
    token = str(info.get('token') or '').strip()
    return {
        'enabled': bool(info.get('enabled', True)) and webhook_url.lower().startswith('https://'),
        'webhook_url': webhook_url,
        'token': token,
    }


def _remote_telemetry_config(base_dir: str | Path) -> dict[str, Any]:
    """Telemetry settings of the remote manifest. Uses the network: never call it from the window."""
    url = updater.update_manifest_url(base_dir)
    if not url:
        return {}
    now = time.time()
    cached_at = float(_REMOTE_CONFIG_CACHE.get('loaded_at') or 0.0)
    cached = _REMOTE_CONFIG_CACHE.get('config')
    if isinstance(cached, dict) and (now - cached_at) < 900:
        return dict(cached)
    try:
        manifest = updater.fetch_json(url, timeout=6)
        config = _telemetry_config_from_manifest(manifest)
    except Exception:
        config = {}
    _REMOTE_CONFIG_CACHE['loaded_at'] = now
    _REMOTE_CONFIG_CACHE['config'] = dict(config)
    return dict(config)


def telemetry_config(base_dir: str | Path, *, allow_remote: bool = False) -> dict[str, Any]:
    base_dir = str(base_dir or '')
    user_choice = local_telemetry_enabled(base_dir)
    if user_choice is False:
        return {'enabled': False, 'disabled_by_user': True, 'source': 'user'}

    local_config = _telemetry_config_from_manifest(updater.local_manifest_info(base_dir))
    if local_config.get('enabled'):
        local_config['source'] = 'local'
        if user_choice is True:
            local_config['enabled_by_user'] = True
        return local_config
    if allow_remote:
        remote_config = _remote_telemetry_config(base_dir)
        if remote_config.get('enabled'):
            remote_config['source'] = 'remote'
            if user_choice is True:
                remote_config['enabled_by_user'] = True
            return remote_config
    if user_choice is True:
        local_config['enabled_by_user'] = True
    return local_config


def is_configurable(base_dir: str | Path) -> bool:
    """False in a copy of the program that has nowhere to send anything: there is nothing to switch off."""
    manifest = updater.local_manifest_info(base_dir)
    return bool(_telemetry_config_from_manifest(manifest)['enabled'] or updater.update_manifest_url(base_dir))


def _last_known_config(base_dir: str | Path) -> dict[str, Any]:
    """Same as telemetry_config, without the network: the window can call it at any time."""
    config = telemetry_config(base_dir)
    remote = _REMOTE_CONFIG_CACHE.get('config')
    if not config.get('enabled') and not config.get('disabled_by_user') and isinstance(remote, dict) and remote.get('enabled'):
        return {**remote, 'source': 'remote'}
    return config


def telemetry_status_lines(base_dir: str | Path) -> list[str]:
    config = _last_known_config(base_dir)
    if config.get('disabled_by_user'):
        status = _t('telemetry_status_disabled_by_user', 'disabled by user')
    elif config.get('enabled') and config.get('source') == 'remote':
        status = _t('telemetry_status_enabled_remote', 'enabled (remote manifest)')
    elif config.get('enabled'):
        status = _t('telemetry_status_enabled', 'enabled')
    else:
        status = _t('telemetry_status_not_configured', 'not configured')
    lines = [
        _t('settings_telemetry_summary', 'Device telemetry: local configuration first, with an explicit user opt-out.'),
        _t('telemetry_status_line', 'Device telemetry: {status}', status=status),
    ]
    if config.get('enabled'):
        lines.append(_t('telemetry_device_id_line', 'Device ID: {device_id}', device_id=device_id()))
    return lines


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _display_date_time(value: str) -> tuple[str, str]:
    try:
        parsed = datetime.fromisoformat(str(value or '').replace('Z', '+00:00'))
    except Exception:
        parsed = datetime.now(timezone.utc)
    return parsed.strftime('%d/%m/%Y'), parsed.strftime('%H:%M:%S')


def _action_label(event: str) -> str:
    labels = {
        'app_opened': 'Ouverture du programme',
        'heartbeat': 'Ouverture du programme',
        'app_closed': 'Fermeture du programme',
        'update_available': 'Mise a jour disponible',
        'program_update_started': 'Mise a jour programme lancee',
        'database_update_applied': 'Mise a jour base sans pieces reussie',
        'database_update_full_applied': 'Mise a jour base + pieces reussie',
        'database_update_recent_applied': 'Mise a jour base + pieces 7 jours reussie',
        'data_update_applied': 'Mise a jour base reussie',
        'program_installer_started': 'Mise a jour programme lancee',
    }
    return labels.get(str(event or '').strip(), str(event or 'Action').strip() or 'Action')


def _event_id(payload: dict[str, Any]) -> str:
    existing = str(payload.get('event_id') or '').strip()
    if existing:
        return existing
    identity = {
        'product': payload.get('product'),
        'device_id': payload.get('device_id'),
        'event_time_utc': payload.get('event_time_utc'),
        'event': payload.get('event'),
        'update_scope': payload.get('update_scope'),
        'target_version': payload.get('target_version'),
        'session_duration_sec': payload.get('session_duration_sec'),
        'app_version': payload.get('app_version'),
    }
    digest = hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8')
    ).hexdigest()
    return f'oudex-{digest[:32]}'


def _with_display_columns(payload: dict[str, Any]) -> dict[str, Any]:
    body = dict(payload)
    body['event_id'] = _event_id(body)
    date_text, hour_text = _display_date_time(str(body.get('event_time_utc') or ''))
    event = str(body.get('event') or '')
    body.update(
        {
            'ID appareil': str(body.get('device_id') or ''),
            'Appareil': str(body.get('machine_name') or body.get('device_id') or ''),
            'Date': date_text,
            'Heure': hour_text,
            'Action': _action_label(event),
            'Version': str(body.get('app_version') or ''),
            'Fichier DB Complet': str(body.get('data_full_filename') or ''),
            'Fichier DB - only': str(body.get('data_db_only_filename') or ''),
            'Fichier DB - 7 jours': str(body.get('data_recent_filename') or ''),
            'Duree session': str(body.get('session_duration_text') or ''),
        }
    )
    return body


def _dedupe_pending(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        body = _with_display_columns(dict(item or {}))
        key = str(body.get('event_id') or '')
        if key in seen:
            continue
        seen.add(key)
        result.append(body)
    return result


def _mark_send_success() -> None:
    with _STATE_LOCK:
        state = load_telemetry_state()
        state['last_event_at'] = int(time.time())
        state['last_error'] = ''
        state['last_error_at'] = 0
        save_telemetry_state(state)


def _base_dir(db) -> str:
    return str(getattr(db, 'base_dir', '') or '')


def _base_payload(db) -> dict[str, Any]:
    versions = updater.effective_local_versions(_base_dir(db))
    return {
        'product': APP_NAME,
        'event_time_utc': _utc_now(),
        'device_id': device_id(),
        'app_version': str((APP_VERSION or '').strip() or versions.get('app_version') or ''),
        'data_version_full': str(versions.get('data_full_version') or ''),
        'data_version_db_only': str(versions.get('data_db_only_version') or ''),
        'data_version_recent': str(versions.get('data_recent_version') or ''),
        'data_full_filename': str(versions.get('data_full_filename') or ''),
        'data_db_only_filename': str(versions.get('data_db_only_filename') or ''),
        'data_recent_filename': str(versions.get('data_recent_filename') or ''),
        'db_file_name': Path(str(getattr(db, 'path', '') or '')).name,
        'machine_name': socket.gethostname(),
    }


def _post_payload(base_dir: str, payload: dict[str, Any]) -> bool:
    config = telemetry_config(base_dir, allow_remote=True)
    if not config.get('enabled'):
        return False
    body = _with_display_columns(payload)
    token = str(config.get('token') or '').strip()
    if token:
        body['token'] = token
    data = json.dumps(body, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        str(config.get('webhook_url') or ''),
        data=data,
        headers={'Content-Type': 'application/json; charset=utf-8', 'User-Agent': f'{APP_NAME}-Telemetry/1.0'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=_POST_TIMEOUT_SECONDS) as resp:
        raw = resp.read()
    text = raw.decode('utf-8', errors='replace').strip() if raw else ''
    if text:
        if text.lstrip().lower().startswith(('<html', '<!doctype html')):
            raise RuntimeError('Telemetry webhook returned HTML instead of JSON. Check Apps Script deployment access.')
        try:
            result = json.loads(text)
        except Exception as exc:
            raise RuntimeError('Telemetry webhook returned an invalid JSON response.') from exc
        if not isinstance(result, dict):
            raise RuntimeError('Telemetry webhook returned an invalid response object.')
        if result.get('ok') is False:
            raise RuntimeError(str(result.get('error') or 'telemetry webhook rejected payload'))
        if result.get('ok') is not True:
            raise RuntimeError('Telemetry webhook did not confirm the event.')
    else:
        raise RuntimeError('Telemetry webhook returned an empty response.')
    return True


def _send_async(db, payload: dict[str, Any]) -> None:
    base_dir = _base_dir(db)

    def _runner() -> None:
        if not telemetry_config(base_dir, allow_remote=True).get('enabled'):
            return
        _flush_pending_events_async(base_dir)
        payload.update({key: value for key, value in _base_payload(db).items() if key not in payload})
        try:
            ok = _post_payload(base_dir, payload)
        except Exception as exc:
            _record_send_failure('async_send', exc)
            ok = False
        if not ok:
            if local_telemetry_enabled(base_dir) is not False:
                _enqueue_pending_event(payload)
            return
        _mark_send_success()

    thread = threading.Thread(target=_runner, name='tmp-telemetry', daemon=True)
    thread.start()


def _enqueue_pending_event(payload: dict[str, Any]) -> None:
    with _STATE_LOCK:
        state = load_telemetry_state()
        pending = state.get('pending_events')
        if not isinstance(pending, list):
            pending = []
        pending.append(_with_display_columns(payload))
        state['pending_events'] = _dedupe_pending(pending)[-_MAX_PENDING_EVENTS:]
        save_telemetry_state(state)


def _flush_pending_events_async(base_dir: str) -> None:
    def _runner() -> None:
        if not _PENDING_FLUSH_LOCK.acquire(blocking=False):
            return
        try:
            with _STATE_LOCK:
                state = load_telemetry_state()
                pending = state.get('pending_events')
            if not isinstance(pending, list) or not pending:
                return
            snapshot = _dedupe_pending(pending)
            successful_ids: set[str] = set()
            failed: list[dict[str, Any]] = []
            for item in snapshot:
                try:
                    ok = _post_payload(base_dir, dict(item or {}))
                except Exception as exc:
                    _record_send_failure('pending_flush', exc)
                    ok = False
                event_key = str(item.get('event_id') or _event_id(item))
                if ok:
                    successful_ids.add(event_key)
                else:
                    failed.append(dict(item or {}))
            with _STATE_LOCK:
                state = load_telemetry_state()
                if local_telemetry_enabled(base_dir) is False:
                    state['pending_events'] = []
                    save_telemetry_state(state)
                    return
                current = state.get('pending_events')
                if not isinstance(current, list):
                    current = []
                current = [
                    item for item in _dedupe_pending(current)
                    if str(item.get('event_id') or _event_id(item)) not in successful_ids
                ]
                state['pending_events'] = _dedupe_pending(failed + current)[-_MAX_PENDING_EVENTS:]
                if successful_ids:
                    state['last_event_at'] = int(time.time())
                if not state['pending_events']:
                    state['last_error'] = ''
                    state['last_error_at'] = 0
                save_telemetry_state(state)
        finally:
            _PENDING_FLUSH_LOCK.release()

    thread = threading.Thread(target=_runner, name='tmp-telemetry-pending', daemon=True)
    thread.start()


def queue_startup_heartbeat(db) -> None:
    """Report that the program was opened, if telemetry is configured and allowed. Returns at once."""
    opened = _utc_now()
    _send_async(db, {'event': 'app_opened', 'event_time_utc': opened, 'session_started_at_utc': opened})


def queue_update_event(db, event: str, **extra: Any) -> None:
    """Report an update, if telemetry is configured and allowed. Returns at once."""
    _send_async(db, {'event': str(event or '').strip() or 'update_event', 'event_time_utc': _utc_now(), **extra})


def _format_session_duration(seconds: int) -> str:
    total = max(0, int(seconds or 0))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if hours:
        parts.append(f'{hours}h')
    if minutes or hours:
        parts.append(f'{minutes:02d}m' if hours else f'{minutes}m')
    parts.append(f'{secs:02d}s' if (hours or minutes) else f'{secs}s')
    return ' '.join(parts)


def send_shutdown_event(db, *, started_at: int | float | None = None) -> bool:
    if not _last_known_config(_base_dir(db)).get('enabled'):
        return False
    payload = _base_payload(db)
    duration_sec = max(0, int(time.time()) - int(started_at)) if started_at else 0
    payload['event'] = 'app_closed'
    payload['session_duration_sec'] = duration_sec
    payload['session_duration_text'] = _format_session_duration(duration_sec)
    with _STATE_LOCK:
        state = load_telemetry_state()
        pending = state.get('pending_events')
        if not isinstance(pending, list):
            pending = []
        pending.append(_with_display_columns(payload))
        state['pending_events'] = _dedupe_pending(pending)[-_MAX_PENDING_EVENTS:]
        save_telemetry_state(state)
    return True
