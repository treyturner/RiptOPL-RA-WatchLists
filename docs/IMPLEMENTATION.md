# Implementation notes

[Installation and usage](../README.md)

## Image identity and publication

The CLI inventories both folders before making requests. It reads ISO9660 sectors, individual LZ4 blocks in ZSO and individual hunks through the pinned libchdr build for CHD v5. Native DVDs and CD-encoded DVDs can contain the same logical disc. The CD reader normalizes cooked and raw Mode 1 and Mode 2 Form 1 data from track one. No intermediate disc is extracted.

On mixed-mode CDs such as *Dynasty Warriors 2*, the ISO volume size can include the audio tracks. The reader accepts a larger size only when it matches the track lengths without CHD padding. Directory and file reads stay within the first data track.

The [PS2 RA hash](https://github.com/RetroAchievements/rcheevos/blob/1376722fa59c223a7e7e79edc978e1c5fb6f74aa/src/hash/rc_hash_disc.c) is MD5 over the case-preserved BOOT2 path from `SYSTEM.CNF` followed by the executable bytes. The path excludes `cdrom0:`, leading backslashes and the ISO version suffix. The CLI targets conventional `AAAA_123.45` startups and [RiptOPL’s 64 MiB limit](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/sources/rahash.cpp). An unsupported startup can still yield a reportable hash.

- Identical images share one request. Different identities sharing a startup block the whole group. A legacy filename prefix that disagrees with BOOT2 blocks both names. Renaming a revision cannot change the embedded identity.
- Filtered scans read startup metadata across both folders so a filename filter cannot hide another revision. Only matches and possible conflicts need executable hashing. A matching legacy prefix can surface a read error or mismatch, but the embedded serial must match before a request. CSV rows, mapping exports and watchlist writes cover only the selection.
- The loader can reuse a list in memory before trying `RA/<startup>.wl` and `.WL` on the launch device. A badge from another share is insufficient. The CLI preserves a single uppercase extension and refuses ambiguous names or a different known hash, even with `--refresh`.
- Downloads must pass RAWL v1 header, size, direct read and optional RAN2 or RANL pointer checks and end in a matching RAH1 hash. The CLI can regenerate malformed lists. Review legacy hashless lists before refreshing them.
- Outputs use same-directory staging, flush, read-back, a destination change check and replacement. Atomicity depends on the filesystem. Avoid concurrent writers and keep the library mounted until completion.

## Batch companion

Compose pins xeRAbora v2.8.0 by digest. UDP requests to loopback port 28194 use packet-source replies through Docker NAT. The UI relay on loopback port 28280 lets the server accept local settings changes. Keep the supplied ports, project and private configuration volume. When upgrading from the old stack, run `docker compose down` before starting the new one. Adding `-v` deletes the stored configuration.

Identification changes the companion’s current game. The CLI checks the dedicated services, login, version and safety state, enables Test Mode and rechecks before identification. It sends only discovery, identification and download requests. Run one batch at a time and leave the settings unchanged until completion. The gameplay companion can remain online with its own ports and storage.

Requests are sequential. Pending responses and transient failures have bounded retries. A transport failure reading `/state` gets one retry before identification. If safety cannot be verified or three consecutive network or upstream failures occur, the CLI stops requesting lists. The summary and deferred rows include the stop reason. Check the companion and rerun without `--refresh` to skip verified lists. A timeout or authentication error never establishes that an image lacks achievements.

## Reports and exit codes

The default report uses the local scan start time in the working directory. If the name already exists, a suffix such as `_1` preserves the previous report. Use `--csv FILE` to override the path or `--no-csv` to opt out. Dry runs never write reports.

Reports use UTF-8 with a byte order mark in scan order, including partial runs. Use an existing parent directory and a destination separate from mapping exports. The report can contain local paths. Treat it as private. Formula-like filenames and reasons receive a leading apostrophe for spreadsheet safety.

| Columns | Meaning |
| --- | --- |
| `folder`, `filename`, `format` | Scanned location and lowercase extension |
| `serial`, `ra_hash` | Embedded startup when representable and every computed hash, including negative responses |
| `result`, `reason` | Primary image outcome and diagnostic, output path or duplicate reference |
| `direct_bytes`, `pointer_nodes`, `nuld_status` | Verified watchlist on disk, including the preserved list after a failed download |

Blank fields mean unavailable. Duplicates inherit the verified list’s measurements. The NULD summary counts each unique verified list once. Over-limit lists are unavailable even if they also contain pointers. Filter `pointer_nodes` to distinguish those cases. Mapping and report write errors appear in the terminal summary.

| Exit | Meaning |
| --- | --- |
| 0 | Completed, possibly with unsupported games, duplicates or NULD warnings |
| 1 | Partial failure, conflict, unverified legacy list or output error |
| 2 | Invalid arguments, library layout or output destination |
| 3 | Companion unavailable, unsafe, signed out or repeatedly failing |
| 4 | Incompatible companion or missing native dependency |
| 130 | Interrupted |

## Console compatibility

Native exFAT and SMB launches send the saved hash periodically via `RAI1`. Native telemetry is restricted on UDPFS Files, UDPFS block, UDPBD and CF. HD Loader / APA launches remain untracked. For UDPFS use the RA-capable Neutrino kit with a static IP, reachable gameplay peer, `ORBIT-RA.txt`, matching `modules/raagent.irx` and writable handoff configuration.

RiptOPL uses NULD as a runtime and bypasses its standalone launcher’s identification request. Older kits hand off only direct reads, dropping the hash trailer. A separate gameplay companion can receive snapshots without identifying the disc. Beta-5044 [passes the saved hash separately](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/platform/sysneutrino.cpp#L1188-L1192) to the [matching agent](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/third_party/orbit-neutrino/raagent/main.c#L143-L212), which sends periodic unsigned identification. Try this pair without mappings. Pointer omission and the 1,216-byte limit still apply.

### Legacy mapping export

`--export-games` is a temporary softcore workaround for older kits. [xeRAbora v2.6.0](https://github.com/hacan359/xerabora/releases/tag/v2.6.0) deprecated `games` and `--game`. The [maintainer plans removal in the next major release](https://github.com/hacan359/xerabora/issues/30#issuecomment-7656194343). Check the gameplay version before upgrading. It may differ from the batch version. Avoid `--game` on v2.5.0 because it can truncate existing mappings. Hardcore requires signed console identification.

1. Stop the gameplay instance. Back up its `games` file and work on a copy outside `RA/`. For a new installation choose a new path.
2. Run `uv run --locked ript-ra-watchlists --root /mnt/opl --export-games ./games`. Only verified watchlists supply mappings. Existing pairs are skipped, conflicting mappings are preserved and reported, and malformed input blocks the merge.
3. Review the results. Install the merged file in the stopped gameplay configuration, preserving ownership and permissions, then restart. The published container uses `/config/xerabora/games`. Never copy the batch instance’s internal table.

## Testing

Run from the checkout after installation. Linux fixture generation needs a C compiler and `chdman` with `createdvd` support, for example Ubuntu 24.04's `mame-tools`. It downloads pinned test inputs into `.build/` and checks a synthetic ISO and a mixed-mode CUE against the upstream rcheevos test vector. Windows can use the same generated `.build/fixtures/` directory. Tests requiring generated fixtures skip when those files are absent.

```sh
uv run --locked python tools/generate_fixtures.py
uv run --locked ruff format --check src tests tools
uv run --locked ruff check src tests tools
uv run --locked pytest -q -m "not container and not authenticated"
docker compose config --quiet
```

**Published-image integration on Linux** requires Docker, OpenSSL and free batch ports. Stop the batch stack first. The test starts a disposable Compose project, points the image at a private HTTPS backend using a temporary certificate, and checks a synthetic login, delayed identification and multi-chunk download. It verifies that the backend receives only login and achievement-set requests. Cleanup removes only the test project's volume.

```sh
RIPT_TEST_CONTAINER=1 uv run --locked pytest -q -m container
```

**Optional authenticated check** requires the running signed-in batch companion and your own known supported image. It performs real lookups in Test Mode without writing a list. Ordinary CI never runs it.

```sh
RIPT_AUTH_IMAGE=/mnt/opl/DVD/example.iso uv run --locked pytest -q -m authenticated
```

## Hardware acceptance

[Hardware results from RiptOPL #785](https://github.com/NathanNeurotic/RiptOPL/issues/785#issuecomment-7688640770) confirm that *Gradius V* on an SCPH-39001 identified correctly at cold boot, sustained tracking and recovered after a mid-game companion restart with no saved mappings. Both internal exFAT HDD and UDPFS Files passed using Neutrino, RiptOPL test build `29c3c627`, its matching `raagent.irx` and xeRAbora v2.5.0 in Test Mode. The report did not verify unlocks. The Beta-5044 and v2.6.0 combination still needs a console test.

Use a legally owned supported game and a cold RiptOPL-RA boot for each scenario. Skip the manual console support check throughout. Record the loader, runtime, batch and gameplay companion versions, storage transport, image hash and observed results. Use a game within the direct-read limit with a direct-read achievement for NULD.

1. **Native core, independent of export.** Generate a list with the dedicated batch companion. With no preseeded mappings, launch directly from internal exFAT and repeat over SMB. Verify the correct disc and achievement set, sustained changing snapshots and tracking in the gameplay UI.
2. **Older RiptOPL/NULD kits, softcore only.** Choose a gameplay version verified to load `games`. Generate the watchlist with the separate batch companion. Stop the gameplay instance, export and install the verified mappings, then restart it. Launch directly via RiptOPL and the RA-capable NULD runtime over UDPFS. Verify the correct image and sustained achievement telemetry. This qualifies only the tested combination.
3. **RiptOPL/NULD without mappings.** Use Beta-5044 with its matching adapted agent or a later kit verified to communicate the saved hash. Launch directly over UDPFS with a previously generated watchlist and a fresh gameplay companion with no preseeded mappings. Verify correct image identification and sustained tracking. Restart the gameplay companion mid-game with no retained mappings and verify that periodic `RAI1` restores identification and tracking without relaunching.

Keep disc images, lists, credentials, achievement data and personal configuration out of the repository.

## License

[MIT](../LICENSE) for this project. Third-party software keeps its own licenses. The build downloads libchdr (BSD-3-Clause) and its bundled dependencies locally. Tests use rcheevos (MIT) and invoke RiptOPL's GPL-licensed `ziso.py` as a separate program. This repository contains no upstream binaries or copied achievement sets.
