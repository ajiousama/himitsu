"""Request only the TVer recovery branch of the existing serialized watchdog.

Uses the continuous BOAT workflow's already-authorized GITHUB_TOKEN, reads
catalogue/run metadata, and never opens playback URLs.
"""
import base64
from datetime import datetime, timezone
import json
import os
import subprocess

REPO = 'ajiousama/himitsu'
WATCHDOG = 'public_sports_watchdog.yml'
ACTIVE = ('queued', 'in_progress', 'waiting', 'requested', 'pending')


def api(path, *args):
    output = subprocess.run(
        ['gh', 'api', path, *args], check=True, capture_output=True,
        text=True, timeout=10,
    ).stdout
    return json.loads(output) if output.strip() else None


def timestamp(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


def check(call=api, clock=lambda: datetime.now(timezone.utc)):
    root = f'repos/{REPO}'
    status = call(f'{root}/contents/tver/live_status.json?ref=main')
    data = json.loads(base64.b64decode(status['content']))
    generated = timestamp(data['generated_at'])
    age = (clock() - generated).total_seconds()
    if age < -60:
        return 'invalid-time'
    if age < 900:
        return 'fresh'
    endpoint = f'{root}/actions/workflows/{WATCHDOG}'
    for state in ACTIVE:
        found = call(f'{endpoint}/runs?branch=main&status={state}&per_page=1')
        if not isinstance(found.get('total_count'), int):
            return 'invalid-run-status'
        if found['total_count']:
            return 'watchdog-active'
    latest = call(f'{endpoint}/runs?branch=main&per_page=1')
    if not isinstance(latest.get('workflow_runs'), list):
        return 'invalid-run-status'
    if latest['workflow_runs']:
        run = latest['workflow_runs'][0]
        if run.get('status') != 'completed':
            return 'watchdog-active'
        if (clock() - timestamp(run['created_at'])).total_seconds() < 180:
            return 'watchdog-recent'
    call(f'{endpoint}/dispatches', '-X', 'POST', '-f', 'ref=main',
         '-F', 'inputs[tver_only]=true')
    return 'requested-tver-only-recovery'


def main():
    if os.environ.get('GITHUB_REPOSITORY') != REPO or not os.environ.get('GH_TOKEN'):
        print('TVer heartbeat: unavailable runner credentials')
        return
    try:
        print('TVer heartbeat: ' + check(), flush=True)
    except Exception as exc:
        # Do not log command output or credentials. BOAT worker remains unaffected.
        print('::warning::TVer heartbeat check failed: ' + type(exc).__name__, flush=True)


if __name__ == '__main__':
    main()
