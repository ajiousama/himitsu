# vod5 (KICK) system

Canonical KICK/VOD system.

- `playlist.m3u`: complete KICK VOD catalog
- `freewifi_live.m3u`: KICK live channels projected into FreeWiFi
- `freewifi_specials.m3u`: optional standalone GMCX specials view (not projected into FreeWiFi)
- root `VOD5` is kept only as a compatibility mirror

FreeWiFi shows KICK LIVE channels and unsplit Nogizaka recordings only. Segmented GCCX VOD and navigation remain in VOD5. Updates must never restore the full VOD5 catalogue into `freewifi`.
