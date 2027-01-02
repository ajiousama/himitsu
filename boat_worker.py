"""Keep acquisition running between GitHub schedule events; publish by owned block."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import time

STATE_FILES = ('boat_auto_state.json', 'today_boat_status.json', 'boat_auto_alert.json')
OUTPUTS = (*STATE_FILES, 'freewifi', 'guides.xml', 'public_sports_epg_local.xml',
           'today_event_counts.json', 'boat_worker_status.json', 'gccx2_live_state.json', 'ganble/epg.xml')


def run(*args, timeout=180):
    return subprocess.run(args, check=True, timeout=timeout)


VOLATILE_JSON_KEYS = {'checked_at', 'generated_at', 'schedule_checked_at', 'sequence', 'last_segment'}


def semantic_json_bytes(data):
    """Remove heartbeat-only fields before deciding whether a commit is useful."""
    try:
        value = json.loads(data.decode('utf-8-sig'))
    except Exception:
        return data

    def clean(item):
        if isinstance(item, dict):
            return {key: clean(val) for key, val in item.items() if key not in VOLATILE_JSON_KEYS}
        if isinstance(item, list):
            return [clean(val) for val in item]
        return item

    return json.dumps(clean(value), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def head_bytes(name):
    result = subprocess.run(['git', 'show', f'HEAD:{name}'], capture_output=True)
    return result.stdout if result.returncode == 0 else None


def semantic_xml_bytes(data):
    """Ignore programme order and whitespace-only changes in shared XMLTV."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(data)
        def normalized(element):
            attrs = tuple(sorted(element.attrib.items()))
            children = tuple(sorted((normalized(child) for child in element), key=repr))
            return (element.tag, attrs, (element.text or '').strip(), children)
        return repr(normalized(root)).encode('utf-8')
    except (ET.ParseError, UnicodeDecodeError):
        return data


def meaningful_output_changed():
    """True only for actual BOAT, playlist or EPG changes."""
    for name in OUTPUTS:
        if name == 'boat_worker_status.json':
            continue
        path = Path(name)
        if not path.exists():
            continue
        before = head_bytes(name)
        after = path.read_bytes()
        if before is None:
            return True
        if name.endswith('.json'):
            changed = semantic_json_bytes(before) != semantic_json_bytes(after)
        elif name.endswith('.xml'):
            changed = semantic_xml_bytes(before) != semantic_xml_bytes(after)
        else:
            changed = before != after
        if changed:
            return True
    return False


def publish(snapshot):
    for attempt in range(5):
        run('git', 'fetch', 'origin', 'main')
        run('git', 'reset', '--hard', 'origin/main')
        for name, content in snapshot.items():
            Path(name).write_bytes(content)
        # Do not overwrite current freewifi/guides with the old checkout's copies.
        # boat_publish.py also refreshes the short-lived CX2 KICK URL.
        run('python', 'boat_publish.py')
        run('python', 'build_today_event_counts.py')
        # The worker polls every minute, but timestamps/cycle counters alone must not
        # create a repository commit. Real stream/EPG/status changes still publish immediately.
        if not meaningful_output_changed():
            print('BOAT content unchanged; heartbeat commit skipped')
            return
        run('git', 'add', *OUTPUTS)
        if subprocess.run(['git', 'diff', '--cached', '--quiet']).returncode == 0:
            return
        run('git', 'commit', '-m', 'Update BOAT verified streams and race EPG [skip ci] [skip render]')
        if subprocess.run(['git', 'push', 'origin', 'HEAD:main'], timeout=90).returncode == 0:
            return
    raise RuntimeError('BOAT publication failed after 5 concurrent-update retries')


def queue_successor():
    repo = os.environ['GITHUB_REPOSITORY']
    # workflow_dispatch is not delayed by the cron scheduler. Concurrency queues
    # the successor while the current worker finishes; it never cancels this run.
    run('gh', 'api', '-X', 'POST',
        f'repos/{repo}/actions/workflows/update_boat_auto.yml/dispatches', '-f', 'ref=main')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--duration', type=int, default=19800)
    args = parser.parse_args()
    run('git', 'config', 'user.name', 'github-actions[bot]')
    run('git', 'config', 'user.email', '41898282+github-actions[bot]@users.noreply.github.com')
    started = time.monotonic()
    successor = False
    cycles = 0
    next_tver_check = 0.0
    tver_check = None
    while True:
        tick = time.monotonic()
        try:
            run('git', 'fetch', 'origin', 'main')
            run('git', 'reset', '--hard', 'origin/main')
            run('python', '-u', 'boat_auto_system.py', timeout=240)
            status = {'checked_at': datetime.now(timezone.utc).isoformat(),
                      'run_id': os.environ.get('GITHUB_RUN_ID'),
                      'cycles': cycles + 1, 'successor_queued': successor,
                      'strategy': 'continuous worker, 60-second retry; 5-minute official race card/result metadata checks and verified-stream probes; CX2 token refresh'}
            snapshot = {name: Path(name).read_bytes() for name in STATE_FILES}
            snapshot['boat_worker_status.json'] = (json.dumps(status, indent=2) + '\n').encode()
            publish(snapshot)
            cycles += 1
        except Exception as exc:
            print(f'::error::BOAT worker cycle failed: {type(exc).__name__}', flush=True)
            if args.once:
                raise
        if args.once:
            break
        # A metadata-only TVer check shares the existing continuous runner's
        # GitHub token. Launch separately so it never delays BOAT acquisition.
        if os.environ.get('GITHUB_ACTIONS') == 'true' and time.monotonic() >= next_tver_check:
            next_tver_check = time.monotonic() + 300
            if tver_check is None or tver_check.poll() is not None:
                try:
                    tver_check = subprocess.Popen(['python', '-u', 'tver/watchdog_tick.py'])
                except OSError:
                    print('::warning::TVer heartbeat launch failed', flush=True)
        elapsed = time.monotonic() - started
        if elapsed >= args.duration - 1800 and not successor:
            try:
                queue_successor()
                successor = True
            except Exception as exc:
                print(f'::error::BOAT successor dispatch failed: {type(exc).__name__}', flush=True)
        if elapsed >= args.duration:
            if not successor:
                raise RuntimeError('no successor queued before worker shutdown')
            break
        time.sleep(max(1, 60 - (time.monotonic() - tick)))


if __name__ == '__main__':
    main()

