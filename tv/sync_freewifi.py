#!/usr/bin/env python3
from pathlib import Path
import json
import re
from urllib.parse import quote
import sys

# Works both as a direct script and inside GitHub Actions.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FREEWIFI = Path("freewifi")
PLAYLIST = Path("tv/playlist.m3u")
START = "## 地上波"
END = "## ラジオ"
CONTRAST_DB = Path("logos/contrast_sources.json")
RAW_BASE = "https://raw.githubusercontent.com/ajiousama/himitsu/main"
MANUAL_START = "# === MANUAL_TV_START ==="
MANUAL_END = "# === MANUAL_TV_END ==="

def strip_retired_naori(text: str) -> str:
    """Exclude old NAORI standard, HD and CS playlist entries."""
    lines = text.splitlines(keepends=True)
    kept = []
    drop_url = False
    for line in lines:
        if line.startswith("#EXTINF:"):
            drop_url = "naori" in line.lower() or "haruka" in line.lower()
            if drop_url:
                continue
        if drop_url:
            if not line.strip():
                continue
            if not line.lstrip().startswith("#"):
                drop_url = False
                continue
            drop_url = False
        kept.append(line)
    return "".join(kept)


def strip_retired_yoitv(text: str) -> str:
    """Never republish retired YoiTV entries, even from an old source snapshot."""
    lines = text.splitlines(keepends=True)
    kept = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#EXTINF:"):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if (j < len(lines) and not lines[j].lstrip().startswith("#")
                    and ("yoitv" in line.casefold()
                         or "/tv/yoitv.php" in lines[j].casefold())):
                i = j + 1
                while i < len(lines) and not lines[i].strip():
                    i += 1
                continue
        kept.append(line)
        i += 1
    return "".join(kept)


def payload():
    text = strip_retired_yoitv(strip_retired_naori(PLAYLIST.read_text(encoding="utf-8-sig", errors="replace")))
    lines = text.splitlines()
    if lines and lines[0].startswith("#EXTM3U"):
        lines = lines[1:]
    return "\n".join(lines).strip() + "\n\n"

def manual_block(text: str) -> str:
    """Keep user-added TV rows across every canonical FreeWiFi rebuild."""
    match = re.search(
        re.escape(MANUAL_START) + r"(.*?)" + re.escape(MANUAL_END),
        text,
        flags=re.S,
    )
    if match:
        body = match.group(1).strip("\n")
        body = strip_retired_naori(body).strip("\n")
    else:
        body = (
            "# 手動追加TV保護枠: この2つのマーカーの間は自動更新でも保持されます。\n"
            "# EXTINF行とURLをここへ手動で追加してください。"
        )
    return MANUAL_START + "\n" + body + "\n" + MANUAL_END


def strip_manual_block(text: str) -> str:
    return re.sub(
        r"\n*" + re.escape(MANUAL_START) + r".*?" + re.escape(MANUAL_END) + r"\n*",
        "\n\n",
        text,
        flags=re.S,
    )


def strip_generated_newblog_vod(text: str) -> str:
    """Remove prior generated replay rows before copying the canonical TV playlist."""
    text = re.sub(
        r"(?m)^# === NEWBLOG_VOD_START ===\n.*?^# === NEWBLOG_VOD_END ===(?:\n|$)",
        "",
        text,
        flags=re.S,
    )
    lines = text.splitlines()
    kept = []
    i = 0
    while i < len(lines):
        if (lines[i].startswith("#EXTINF:")
                and re.search(r'tvg-id="newblog\.vod\.[^"]+"', lines[i])):
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            if i < len(lines) and not lines[i].lstrip().startswith("#"):
                i += 1
            continue
        kept.append(lines[i])
        i += 1
    return "\n".join(kept)


def reuse_known_contrast_logos(text: str) -> tuple[str, int]:
    """Reuse already-generated local contrast logos without fetching/rebuilding images."""
    if not CONTRAST_DB.exists():
        return text, 0
    try:
        db = json.loads(CONTRAST_DB.read_text(encoding="utf-8"))
    except Exception:
        return text, 0

    replaced = 0
    for source, meta in db.items():
        if not isinstance(source, str) or not isinstance(meta, dict):
            continue
        relpath = meta.get("path")
        if not isinstance(relpath, str) or not relpath or not Path(relpath).is_file():
            continue
        count = text.count(source)
        if not count:
            continue
        local = f"{RAW_BASE}/{quote(relpath, safe='/._-')}"
        text = text.replace(source, local)
        replaced += count
    return text, replaced


def validate_source_groups(text: str) -> None:
    """Refuse to publish TV metadata that reverts the protected source groups."""
    legacy_groups = {"地上波", "BS", "CS", "その他", "グリーンCh"}
    for line in text.splitlines():
        if not line.startswith("#EXTINF:"):
            continue
        match = re.search(r'group-title="([^"]+)"', line)
        group = match.group(1) if match else ""
        name = line.rsplit(",", 1)[-1]
        if "（newblog系）" in name and group in legacy_groups:
            raise RuntimeError(f"newblog source group reverted: {name} => {group}")
        if "(5002直)" in name and group in {"地上波", "BS", "CS"}:
            raise RuntimeError(f"5002 source group reverted: {name} => {group}")
        if name.startswith("グリーンチャンネル") and group != "今日の開催場":
            raise RuntimeError(f"Green Channel group reverted: {name} => {group}")


GCH_SINORI_ID = "グリーンチャンネル_jp"
GCH_SINORI_URL = "https://ri.shinori.my.id/pxx.php?shk_cid=bs14"
JRA_START = "# === TODAY_JRA_START ==="
JRA_END = "# === TODAY_JRA_END ==="


def remove_jra_owned_gch_duplicate(tv_payload: str, freewifi_text: str) -> str:
    """Exclude GCH sinori from FreeWiFi, regardless of the JRA-managed block.

    Its canonical TV source stays untouched; the user-approved FreeWiFi MAIN
    routes are HQ, 5002-direct and Coffee only.
    """
    lines = tv_payload.splitlines()
    result = []
    i = 0
    removed = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#EXTINF:") and f'tvg-id="{GCH_SINORI_ID}"' in line:
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and lines[j].strip() == GCH_SINORI_URL:
                removed += 1
                i = j + 1
                continue
        result.append(line)
        i += 1
    if removed > 1:
        raise RuntimeError("Multiple canonical GCH Shinori entries")
    return "\n".join(result).rstrip() + "\n"



def source_key(extinf: str) -> tuple[str, str]:
    """Identity of one canonical TV provider row, independent of mutable URL."""
    cid = re.search(r'tvg-id="([^"]+)"', extinf)
    group = re.search(r'group-title="([^"]+)"', extinf)
    if not cid or not group:
        return None  # User-created M3U rows may omit one of these fields.
    return group.group(1), cid.group(1)


def entry_spans(text: str):
    """Return (first line, URL line, key, metadata, URL) for safe M3U edits."""
    lines = text.splitlines(keepends=True)
    result = []
    i = 0
    while i < len(lines):
        if not lines[i].startswith('#EXTINF:'):
            i += 1
            continue
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or lines[j].startswith(('#EXTVLCOPT:', '#KODIPROP:', '#EXTHTTP:'))):
            j += 1
        if j == len(lines) or lines[j].lstrip().startswith('#'):
            raise RuntimeError(f'Malformed TV M3U entry at line {i + 1}')
        result.append((i, j, source_key(lines[i]), lines[i], lines[j]))
        i = j + 1
    return lines, result


def overlay_canonical_tv(current: str, canonical: str) -> str:
    """Preserve hand-edited rows/order and replace only canonical provider rows.

    The old full-section overwrite erased Coffee and other manually arranged
    channels. TV's 5002/Shinori/TVer rows are matched by (group, tvg-id);
    the other rows and their positions are not owned by the TV source builder.
    """
    source_lines, source_rows = entry_spans(canonical)
    canonical_by_key = {}
    for i, j, key, _, _ in source_rows:
        if key is None:
            raise RuntimeError('Canonical TV entry is missing tvg-id or group-title')
        if key in canonical_by_key:
            raise RuntimeError(f'Duplicate canonical TV source: {key}')
        canonical_by_key[key] = (source_lines[i], source_lines[j])

    # Migrate December 1, 2026 BS/CS channel reclassification without
    # leaving a duplicate of the previous (group, tvg-id) entry behind.
    current_lines = current.splitlines(keepends=True)
    migrations = {
        "日本映画専門チャンネル_jp": ("BS ", "CS "),
        "時代劇専門チャンネル_jp": ("CS ", "BS "),
    }
    for n, line in enumerate(current_lines):
        if not line.startswith("#EXTINF:"):
            continue
        for channel_id, (before, after) in migrations.items():
            if f'tvg-id="{channel_id}"' in line:
                current_lines[n] = line.replace(f'group-title="{before}', f'group-title="{after}', 1)
    current = "".join(current_lines)
    lines, existing = entry_spans(current)
    seen = set()
    replacements = 0
    for i, j, key, _, _ in existing:
        if key not in canonical_by_key:
            continue
        # A duplicate canonical entry must never be silently published.
        if key in seen:
            raise RuntimeError(f'Duplicate TV source in FreeWiFi: {key}')
        seen.add(key)
        inf, uri = canonical_by_key[key]
        lines[i], lines[j] = inf, uri
        replacements += 1

    merged = ''.join(lines)
    # New canonical providers belong in the appropriate section. Append them
    # just before the next heading; do not reorder any user-controlled row.
    missing = [(key, canonical_by_key[key]) for key in canonical_by_key if key not in seen]
    for key, (inf, uri) in missing:
        group = key[0]
        if group.startswith('地上波'):
            boundary = '## BS'
        elif group.startswith('BS'):
            boundary = '# === GREEN_CHANNEL_PERSISTENT_START ==='
        elif group.startswith('CS'):
            boundary = MANUAL_START
        elif group == '今日の開催場':
            # GCH is normally suppressed by remove_jra_owned_gch_duplicate.
            boundary = '# === GREEN_CHANNEL_PERSISTENT_END ==='
        else:
            raise RuntimeError(f'Unexpected canonical TV section: {key}')
        index = merged.find(boundary)
        if index < 0:
            raise RuntimeError(f'TV insert boundary missing for {key}: {boundary}')
        merged = merged[:index] + inf.rstrip('\n') + '\n' + uri.rstrip('\n') + '\n\n' + merged[index:]

    print(f'TV canonical overlay: refreshed={replacements}, added={len(missing)}, user order preserved')
    return merged


def main():
    text = FREEWIFI.read_text(encoding="utf-8-sig", errors="replace")
    base = strip_generated_newblog_vod(text)
    a = base.find(START)
    b = base.find(END, a + len(START))
    if a < 0 or b < 0:
        raise SystemExit("TV section boundary missing in freewifi")

    source = remove_jra_owned_gch_duplicate(payload(), base)
    updated = base[:a] + overlay_canonical_tv(base[a:b], source) + base[b:]
    updated, reused = reuse_known_contrast_logos(updated)
    updated = strip_retired_yoitv(strip_retired_naori(updated))
    from scripts.normalize_freewifi_after_refresh import normalize
    updated = normalize(updated)
    validate_source_groups(updated)
    if "/tv/yoitv.php" in updated.casefold() or any(
            "yoitv" in line.casefold() for line in updated.splitlines()
            if line.startswith("#EXTINF:")):
        raise SystemExit("Retired YoiTV entry detected in FreeWiFi; refusing publish")
    if "haruka" in updated.lower():
        raise SystemExit("Retired HARUKA entry detected in FreeWiFi; refusing publish")
    if "naori" in updated.lower():
        raise SystemExit("Retired NAORI entry detected in FreeWiFi; refusing publish")
    FREEWIFI.write_text(updated.rstrip() + "\n", encoding="utf-8")
    print(
        f"TV synced from tv/playlist.m3u; manual TV order/Coffee preserved; "
        f"reused contrast logos={reused}"
    )

if __name__ == "__main__":
    main()
