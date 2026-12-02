#!/usr/bin/env python3
"""Read-only HARUKA catalog probe for yovi recovery checks.

The probe checks the fixed host currently published in yovi plus the two
historical DNS aliases. HTTP/HLS availability, manifest progression and the
latest MPEG-TS segment are recorded separately so a frozen clip is not called
LIVE.
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "diagnostics" / "haruka_catalog.json"
OUTPUT = ROOT / "diagnostics" / "haruka_full_check_latest.json"
HOSTS = (
    "http://14.241.72.93:9394",
    "http://haruka-ip.f5.si:9394",
    "http://ha-ip.f5.si:9394",
)
HEADERS = {
    "User-Agent": "VLC/3.0.24",
    "Accept": "application/vnd.apple.mpegurl,*/*",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SEQUENCE = re.compile(r"(?m)^#EXT-X-MEDIA-SEQUENCE:(\d+)\s*$")


def stream_url(base: str, stream_no: int) -> str:
    return f"{base}/stream/{stream_no}.m3u8"


def resolve_host(base: str) -> list[str]:
    hostname = urllib.parse.urlsplit(base).hostname
    if not hostname:
        return []
    try:
        return sorted({row[4][0] for row in socket.getaddrinfo(hostname, 9394)})
    except OSError:
        return []


def manifest_snapshot(base: str, stream_no: int) -> dict:
    url = stream_url(base, stream_no)
    started = time.monotonic()
    try:
        request = urllib.request.Request(url, headers=HEADERS)
        with OPENER.open(request, timeout=7) as response:
            status = response.status
            content_type = response.headers.get("Content-Type", "")
            body = response.read(65536).decode("utf-8", errors="replace")
        is_hls = body.lstrip("\ufeff").startswith("#EXTM3U")
        sequence = SEQUENCE.search(body)
        segments = [
            line.strip()
            for line in body.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        last_segment = urllib.parse.urljoin(url, segments[-1]) if segments else None
        return {
            "status": status,
            "reason": "hls" if is_hls else "http_200_non_hls",
            "content_type": content_type,
            "hls": is_hls,
            "endlist": "#EXT-X-ENDLIST" in body,
            "sequence": int(sequence.group(1)) if sequence else None,
            "last_segment": last_segment,
            "elapsed_ms": round((time.monotonic() - started) * 1000),
        }
    except urllib.error.HTTPError as exc:
        return {
            "status": exc.code,
            "reason": f"http_{exc.code}",
            "hls": False,
            "elapsed_ms": round((time.monotonic() - started) * 1000),
        }
    except (OSError, ValueError, urllib.error.URLError) as exc:
        reason = type(getattr(exc, "reason", exc)).__name__
        return {
            "status": None,
            "reason": reason,
            "hls": False,
            "detail": str(exc)[:180],
            "elapsed_ms": round((time.monotonic() - started) * 1000),
        }


def advanced(first: dict, second: dict) -> bool:
    if not first.get("hls") or not second.get("hls"):
        return False
    seq1, seq2 = first.get("sequence"), second.get("sequence")
    seg1, seg2 = first.get("last_segment"), second.get("last_segment")
    return bool(
        seq1 is not None
        and seq2 is not None
        and seq2 > seq1
        and seg1
        and seg2
        and seg2 != seg1
    )


def probe_segment(snapshot: dict) -> dict:
    url = snapshot.get("last_segment")
    if not url:
        return {"ok": False, "reason": "no_segment"}
    started = time.monotonic()
    try:
        request = urllib.request.Request(
            url, headers={**HEADERS, "Range": "bytes=0-4095"}
        )
        with OPENER.open(request, timeout=8) as response:
            data = response.read(4096)
            status = response.status
        sync = len(data) >= 377 and data[0] == 0x47 and data[188] == 0x47
        return {
            "ok": sync,
            "status": status,
            "reason": "mpeg_ts" if sync else "not_mpeg_ts",
            "bytes": len(data),
            "elapsed_ms": round((time.monotonic() - started) * 1000),
        }
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code, "reason": f"http_{exc.code}"}
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return {"ok": False, "status": None, "reason": type(exc).__name__, "detail": str(exc)[:180]}


def summarize(results: list[dict]) -> dict:
    summary: dict[str, dict] = {}
    for base in HOSTS:
        subset = [row for row in results if row["base"] == base]
        by_category = {}
        for category in ("terrestrial", "BS", "CS"):
            group = [row for row in subset if row["category"] == category]
            by_category[category] = {
                "total": len(group),
                "http_200": sum(row["first"].get("status") == 200 for row in group),
                "http_404": sum(row["first"].get("status") == 404 for row in group),
                "hls": sum(bool(row["first"].get("hls")) for row in group),
                "advancing": sum(bool(row.get("advancing")) for row in group),
                "fresh_ts": sum(bool(row.get("segment", {}).get("ok")) for row in group),
                "reasons": dict(Counter(row["first"].get("reason", "unknown") for row in group)),
            }
        summary[base] = by_category
    return summary


def main() -> None:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))["entries"]
    jobs = [(base, entry) for base in HOSTS for entry in catalog]
    with concurrent.futures.ThreadPoolExecutor(max_workers=32) as pool:
        first = list(pool.map(lambda job: manifest_snapshot(job[0], job[1]["stream_no"]), jobs))

    candidates = [i for i, snap in enumerate(first) if snap.get("hls") and not snap.get("endlist")]
    if candidates:
        time.sleep(20)
    second: dict[int, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
        values = list(pool.map(lambda i: manifest_snapshot(jobs[i][0], jobs[i][1]["stream_no"]), candidates))
    second.update(zip(candidates, values))

    progressing = [i for i in candidates if advanced(first[i], second[i])]
    segments: dict[int, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
        values = list(pool.map(lambda i: probe_segment(second[i]), progressing))
    segments.update(zip(progressing, values))

    results = []
    for i, ((base, entry), initial) in enumerate(zip(jobs, first)):
        row = {
            **entry,
            "base": base,
            "url": stream_url(base, entry["stream_no"]),
            "first": initial,
            "advancing": i in progressing,
        }
        if i in second:
            row["second"] = second[i]
        if i in segments:
            row["segment"] = segments[i]
        results.append(row)

    payload = {
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "method": "HTTP manifest, 20-second HLS progression, latest MPEG-TS segment",
        "catalog_entries": len(catalog),
        "hosts": {base: resolve_host(base) for base in HOSTS},
        "summary": summarize(results),
        "results": results,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
    recovered_cs = [
        row for row in results
        if row["category"] == "CS" and row.get("advancing") and row.get("segment", {}).get("ok")
    ]
    print("Recovered CS (advancing HLS + MPEG-TS):", len(recovered_cs))
    for row in recovered_cs:
        print(row["base"], row["stream_no"], row["channel_name"])


if __name__ == "__main__":
    main()
