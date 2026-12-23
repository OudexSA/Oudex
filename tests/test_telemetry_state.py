from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import support  # noqa: F401  (isolates the run from the real user data)

from app.qt_ui.services import telemetry


def _payload(event: str, stamp: str) -> dict[str, object]:
    return {
        'product': 'Oudex',
        'device_id': 'device-1',
        'machine_name': 'PC-1',
        'event_time_utc': stamp,
        'event': event,
        'app_version': '4.4.2',
    }


class TelemetryStateTests(unittest.TestCase):
    def test_event_id_is_stable_and_distinguishes_events(self) -> None:
        opened = _payload('app_opened', '2026-07-11T10:00:00Z')
        self.assertEqual(telemetry._event_id(opened), telemetry._event_id(dict(opened)))
        self.assertNotEqual(
            telemetry._event_id(opened),
            telemetry._event_id(_payload('app_closed', '2026-07-11T10:00:00Z')),
        )

    def test_pending_queue_deduplicates_retries(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state_path = Path(temp_dir) / 'telemetry_state.json'
            with patch.object(telemetry, 'telemetry_state_path', return_value=state_path):
                payload = _payload('app_opened', '2026-07-11T10:00:00Z')
                telemetry._enqueue_pending_event(payload)
                telemetry._enqueue_pending_event(dict(payload))
                state = telemetry.load_telemetry_state()
                self.assertEqual(1, len(state['pending_events']))

    def test_flush_does_not_resurrect_or_drop_concurrent_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state_path = Path(temp_dir) / 'telemetry_state.json'
            old_event = telemetry._with_display_columns(
                _payload('app_closed', '2026-07-11T09:00:00Z')
            )
            new_event = _payload('app_opened', '2026-07-11T10:00:00Z')

            def fake_post(_base_dir: str, payload: dict[str, object]) -> bool:
                if payload.get('event_id') == old_event['event_id']:
                    telemetry._enqueue_pending_event(new_event)
                return True

            with (
                patch.object(telemetry, 'telemetry_state_path', return_value=state_path),
                patch.object(telemetry, '_post_payload', side_effect=fake_post),
            ):
                telemetry.save_telemetry_state({'pending_events': [old_event]})
                telemetry._flush_pending_events_async('N:\\')
                deadline = time.time() + 3
                while telemetry._PENDING_FLUSH_LOCK.locked() and time.time() < deadline:
                    time.sleep(0.01)
                state = telemetry.load_telemetry_state()
                pending = state['pending_events']
                self.assertEqual(1, len(pending))
                self.assertEqual('app_opened', pending[0]['event'])


if __name__ == '__main__':
    unittest.main()
