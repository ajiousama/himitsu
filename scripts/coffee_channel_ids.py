#!/usr/bin/env python3
"""Migrate retired Coffee slug URLs to the dynamic FreeWiFi resolver."""
from __future__ import annotations

from pathlib import Path
import re
import sys

RESOLVER = "https://freewifi-coffee-production.up.railway.app/coffee"

LEGACY_TO_MASTER = {
    "nhk_g": "nhk_g_tky",
    "nhk_g_osaka": "gx06",
    "nhk_e": "gd02",
    "tbs": "gd04",
    "mbs": "gx01",
    "tv_asahi": "gd06",
    "abc": "gx02",
    "tv_tokyo": "gd07",
    "tv_osaka": "gx05",
    "fuji_tv": "gd05",
    "kansai_tv": "gx03",
    "ntv": "gd03",
    "ytv": "gx04",
    "tokyo_mx1": "gd08",
    "sun": "gx07",
    "tokyo_mx2": "tokyo_mx2",
    "kbs": "kbs",
    "bs_ntv": "bs02",
    "bs_tv_tokyo": "bs05",
    "nhk_bs": "bs11",
    "bs_tbs": "bs04",
    "bs_10_premium": "bs08",
    "jcom_bs": "bs31",
    "nhk_bs4k": "bs01",
    "bs_asahi": "bs03",
    "bs_fuji": "bs06",
    "wowow_prime": "bs12",
    "wowow_cinema": "bs07",
    "wowow_live": "bs20",
    "jsport_1": "bs18",
    "jsport_2": "bs19",
    "jsport_3": "bs21",
    "jsport_4": "bs22",
    "nihon_eiga_senmon": "bs23",
    "animax": "bs15",
    "fishing_vision": "bs25",
    "bs_12": "bs_12",
    "bs_yoshimoto": "bs_yoshimoto",
    "bs10": "bs10",
    "bs11": "bs_11",
    "nhk_bs_2": "nhk_bs_2",
    "wowow_plus": "wowow_plus",
    "tbs_news": "cs11",
    "nittele_g+": "cs02",
    "fuji_tv_next": "cs26",
    "sky_a": "cs01",
    "gaora_sports": "cs17",
    "space_shower_tv": "bs26",
    "kayo_pops": "cs13",
    "mtv": "cs18",
    "disney_junior": "cs23",
    "disney_channel": "bs24",
    "family_gekijyo": "cs20",
    "mondo_tv": "cs21",
    "toei_channel": "cs27",
    "home_drama_channel": "cs05",
    "channel_ginga": "cs29",
    "tabi_channel": "cs12",
    "movie_plus": "movie_plus",
    "national_geographic_japan": "cs10",
    "lala_tv": "cs19",
    "takarazuka_sky_stage": "cs28",
    "kids_station_tv": "cs07",
    "animal_planet": "cs24",
    "bbc_news": "cs15",
    "cnnj": "cs16",
    "cartoon_network": "cs25",
    "discovery_channel": "cs08",
    "eisei_gekijo": "cs22",
    "golf_network": "cs03",
    "history": "cs09",
    "jidaigeki_senmon": "cs04",
    "music_japan_tv": "cs06",
    "at-x": "at-x",
    "action_channel": "action_channel",
    "dlife": "dlife",
    "fighting_tv_samurai": "fighting_tv_samurai",
    "fuji_tv_one": "fuji_tv_one",
    "fuji_tv_two": "fuji_tv_two",
    "kbs_world": "kbs-world_jp",
    "kntv": "kntv",
    "me-tele_next": "me-tele_next",
    "mnet": "mnet_jp",
    "music_on_tv": "music_on_tv",
    "mystery_channel": "mystery_channel",
    "neco_ch": "neco_ch",
    "nittele_plus": "nittele_plus",
    "ntv_news24": "ntv_news24",
    "sport_live_plus": "sport_live_plus",
    "tbs_channel_1": "tbs_channel_1",
    "tbs_channel_2": "tbs_channel_2",
    "tv_asahi_channel_1": "tv_asahi_channel_1",
    "tv_asahi_channel_2": "tv_asahi_channel_2",
    "the_cinema": "the_cinema",
    "shogi_channel": "shogi_channel",
    "nouvelle_paradise": "nouve_para",
    "pigoo_nsfw": "pigoo_nsfw",
    "v_paradise_nsfw": "v_paradise_nsfw",
    "weather_news": "weather_news",
    "green_channel": "bs14",
}

LEGACY_URL = re.compile(
    r"https://coffee\.linxei\.biz\.id/stream/jp/([^/]+)/"
    r"(?:replay|stream-output)\.m3u8\?mode=hls"
)


def replace_legacy_coffee_urls(text: str) -> str:
    missing: set[str] = set()

    def replacement(match: re.Match[str]) -> str:
        slug = match.group(1)
        channel = LEGACY_TO_MASTER.get(slug)
        if not channel:
            missing.add(slug)
            return match.group(0)
        return f"{RESOLVER}?ch={channel}"

    updated = LEGACY_URL.sub(replacement, text)
    if missing:
        raise ValueError("Unknown Coffee channel slug(s): " + ", ".join(sorted(missing)))
    return updated


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("usage: coffee_channel_ids.py FILE [FILE ...]")
    for raw in sys.argv[1:]:
        path = Path(raw)
        current = path.read_text(encoding="utf-8-sig")
        updated = replace_legacy_coffee_urls(current)
        if updated != current:
            path.write_text(updated, encoding="utf-8")
            print(f"{path}: Coffee resolver URLs applied")
        else:
            print(f"{path}: already current")


if __name__ == "__main__":
    main()
