"""Read only public playlist/catalogue/XMLTV metadata; never open stream URLs."""
import datetime as dt
import json
import re
import urllib.request
import xml.etree.ElementTree as ET

ROOT = "https://ajiousama.github.io/himitsu/"
def get(path):
    with urllib.request.urlopen(ROOT + path + "?check=" + str(int(dt.datetime.now().timestamp())), timeout=20) as response:
        return response.read()
def epoch(value):
    return dt.datetime.strptime(value, "%Y%m%d%H%M%S %z").timestamp()

status = json.loads(get("tver/live_status.json"))
generated = dt.datetime.fromisoformat(status["generated_at"].replace("Z", "+00:00")).timestamp()
now = dt.datetime.now(dt.timezone.utc).timestamp()
def current(entry, at):
    return entry["start_at"] <= at < entry["end_at"]
scheduled = {row["tvg_id"]: row for row in status["schedule"] if row["tvg_id"].startswith("tver.special.")}
expected = {cid for cid, row in scheduled.items() if current(row, generated)}
latest = {cid for cid, row in scheduled.items() if current(row, now)}
m3u = get("freewifi").decode("utf-8-sig")
actual = set(re.findall(r'tvg-id="(tver\.special\.[^"]+)"', m3u))
overlay = ET.fromstring(get("tver/tver_epg.xml"))
programmes = {p.get("channel") for p in overlay.findall("programme") if p.get("channel","").startswith("tver.special.") and epoch(p.get("start")) <= generated < epoch(p.get("stop"))}
print("generated_at", status["generated_at"], "age_seconds", int(now-generated))
print("active ids", len(expected), "M3U", len(actual), "EPG", len(programmes))
print("M3U matches published catalogue:", actual == expected)
print("EPG matches published catalogue:", programmes == expected)
print("current window matches published catalogue:", latest == actual)
for cid in sorted(expected | actual | programmes | latest):
    print(cid, "catalogue", cid in expected, "M3U", cid in actual, "EPG", cid in programmes, "current", cid in latest)
if not (actual == expected == programmes):
    raise SystemExit(1)
