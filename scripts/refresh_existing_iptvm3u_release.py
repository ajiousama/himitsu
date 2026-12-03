"""Keep the installed app's existing architecture and change only its source list."""
import re
import sys
from zipfile import ZipFile
from pathlib import Path

old, new = map(Path, sys.argv[1:3])
asset = "assets/js/playlist-worker.js"
retired = b"https://raw.githubusercontent.com/ajiousama/himitsu/main/general_youtube.m3u"
with ZipFile(old) as source, ZipFile(new, "w") as target:
    assert source.namelist().count(asset) == 1
    assert "lib/armeabi-v7a/libffmpegJNI.so" in source.namelist()
    for info in source.infolist():
        p = info.filename.lower()
        if p == "stamp-cert-sha256" or re.fullmatch(
            r"meta-inf/[^/]+\.(?:sf|rsa|dsa|ec|mf)", p
        ):
            continue
        data = source.read(info)
        if info.filename == asset:
            data, changed = re.subn(rb",\r?\n[^\r\n]*" + re.escape(retired) + rb"['\"]", b"", data)
            start = data.index(b"function grabIptvM3uDefault(")
            end = data.index(b"function grabPlaylist(", start)
            preset = data[start:end].replace(bytes((92, 116)), bytes((9,))).replace(bytes((92, 92)), bytes((92,)))
            data = data[:start] + preset + data[end:]
            assert changed == 1 and retired not in data
            assert b"/main/freewifi" in data and b"/main/radio.m3u" in data
        target.writestr(info, data)
with ZipFile(new) as target:
    assert target.testzip() is None
    assert retired not in target.read(asset)
