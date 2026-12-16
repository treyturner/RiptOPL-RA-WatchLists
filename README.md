# RiptOPL-RA WatchLists

Prepare RetroAchievements watchlists on a PC so RiptOPL-RA can load them at launch without a manual **RA: Check Game Support** for each PS2 game. The CLI reads one mounted library, asks a dedicated xeRAbora instance to compile the lists, and saves them under `RA/` in that library.

**Using UDPFS or Neutrino?** Install the matching loader and agent from the [RiptOPL-RA kit](https://github.com/NathanNeurotic/RiptOPL/releases/tag/rolling-ra). Build Beta-5044 includes a modified NULD agent that sends the image hash. See [Console setup](#console-setup) for the hardware checks and [NULD mappings](#nuld-mappings) for the temporary softcore-only fallback on older kits.

## Install

Use a 64-bit Windows or Linux PC with Git, [uv](https://docs.astral.sh/uv/getting-started/installation/), and a local Docker Engine with Compose v2 or later. On Windows use Docker Desktop in Linux containers mode. Python 3.12–3.14 is supported. `uv` can install Python for you.

### Linux

On Ubuntu install the prerequisites and open a fresh terminal after installing uv.

```sh
sudo apt-get install git build-essential cmake
curl -LsSf https://astral.sh/uv/install.sh | sh
```

```sh
git clone https://github.com/treyturner/RiptOPL-RA-WatchLists.git
cd RiptOPL-RA-WatchLists
uv sync --locked
uv run --locked python tools/build_libchdr.py
```

### Windows

Install Git and Docker Desktop. For CHD support install Visual Studio Build Tools with **Desktop development with C++**, the Windows SDK and CMake. Run the following in PowerShell and reopen the terminal if needed.

```powershell
winget install --id astral-sh.uv -e
```

```powershell
git clone https://github.com/treyturner/RiptOPL-RA-WatchLists.git
cd RiptOPL-RA-WatchLists
uv sync --locked
uv run --locked python tools/build_libchdr.py
```

**CHD only** — The last command in each setup downloads a SHA-256-verified [libchdr revision](https://github.com/rtissera/libchdr/tree/72db197125ab29f1ef3bec4066884ec0e10851c8), builds it with block CRC verification and probes the shared library in `.native/`. Run it again after changing architectures or updating the pinned revision. ISO and ZSO work without CMake or libchdr. The Python lockfile covers Python packages only. Run the CLI from the checkout.

## Start the batch companion

If upgrading from v2.5.0, run `docker compose down` first to remove the old services while keeping the configuration volume. Start the pinned v2.6.0 stack with the following command.

```sh
docker compose up -d --wait
```

Open [Settings on the local web UI](http://127.0.0.1:28280/), sign in to RetroAchievements, and save your [Web API key](https://retroachievements.org/settings). Use a private, trusted Docker host. The CLI verifies login. The basic identification path works without a Web API key in the synthetic test. Keep tokens, keys, passwords and personal settings in xeRAbora. Never enter them on the command line or commit them.

Compose uses the [published xeRAbora image](https://github.com/treyturner/docker-xeRAbora) at `ghcr.io/treyturner/xerabora:v2.6.0` pinned by digest, the bundled HTTP healthcheck and a dedicated named volume at `/config` for UID/GID 10001. Your library stays on the host. No image build or library mount is involved.

| On this PC | In the companion | Purpose |
| --- | --- | --- |
| `127.0.0.1:28194/udp` | `18194/udp` | Unicast discovery and watchlist transfer |
| `127.0.0.1:28280/tcp` | `18281/tcp` → `127.0.0.1:18280` | Settings and status through a loopback relay |

The relay shares the server's network namespace because xeRAbora accepts settings changes only from IPv4 loopback. The UDP client asks for replies to the packet source with `0.0.0.0 0`, so Docker's return path handles address translation. Use the supplied project name, volume, ports and images. Keep both host bindings private.

**Keep the batch companion separate from the one used by the PS2.** The v2.6.0 pin applies only to generation. The gameplay companion can run a different version. The batch query tells only the private instance which image you have and can change its current game, mappings and caches. Do not point it at a gameplay volume or connect a console to it. There is no live-host override. A gameplay service with separate storage and ports can remain up during generation. Stop it before updating its `games` file if you use the workaround below.

Before discovery the CLI checks the local Compose services, version, login, console and hardcore state. It enables and verifies **Test Mode**, which uses spectator and encore modes in v2.6.0. It checks again before each identification packet and stops network work if safety checks fail. Run one batch at a time and leave the UI settings alone until it finishes. Test Mode remains enabled until changed or the service restarts. This still requires access to RetroAchievements to look up games. The CLI sends only `RAP1`, `RAQ1` and `RAG1`. It sends no telemetry, achievements, executable checksums or patch flags.

## Generate watchlists

Supply the directory containing `CD/` or `DVD/`. For example, a mounted exFAT PS2 drive, SMB/NFS mount, Windows share or local directory exported by PS2-Servers works as an ordinary filesystem.

```text
OPL/
├── CD/
│   └── Game.chd
├── DVD/
│   ├── Another Game.ZSO
│   └── SLUS_209.80.Example.iso
└── RA/
    └── SLUS_209.80.wl
```

Only immediate regular files with `.iso`, `.zso` or `.chd` extensions are candidates, ignoring extension case. Use real directories. File symlinks and subdirectories are skipped. Leave the library unchanged during a run. The program opens images read-only and creates `RA/` only when publishing a list.

### Linux examples

```sh
uv run --locked ript-ra-watchlists --root /mnt/opl --dry-run --verbose
uv run --locked ript-ra-watchlists --root /mnt/opl
uv run --locked ript-ra-watchlists --root /mnt/opl --refresh
```

### PowerShell examples

```powershell
uv run --locked ript-ra-watchlists --root 'E:\' --dry-run
uv run --locked ript-ra-watchlists --root 'E:\'
uv run --locked ript-ra-watchlists --root '\\nas\PS2 Games' --refresh
```

| Option | Behavior |
| --- | --- |
| `--root DIR` | Required exactly once. At least one of `CD/` and `DVD/` must exist. |
| `--dry-run` | Read images and existing output, report planned requests and mapping additions. No CLI writes or companion contact. Support for missing lists remains unknown. |
| `--verbose` | Show the startup and RA hash per image. |
| `--refresh` | Request replacements even for matching lists and legacy hashless lists. A conflicting known hash always blocks replacement. |
| `--export-games FILE` | Temporary, softcore-only workaround for older RiptOPL/NULD kits. Merge verified pairs into a staging copy or a stopped gameplay companion's `games` file. Requires a version that still reads the file. Its parent directory must exist. |

The tool inventories the library first, then requests one list per unique identity. Normal runs skip matching files. Existing verified files can supply mappings offline. Hashing repeats on later runs so changes to the executable are detected even if the filename stays the same. There is no persistent CLI cache. xeRAbora itself can reuse its last positive or negative result. To force a fresh server lookup after a set changes, run `docker compose down` followed by `docker compose up -d --wait` before `--refresh`.

## Console setup

1. Finish the run and review conflicts. Flush and safely eject a removable drive before reconnecting it. Ensure network shares let the console or file server read `RA/`.
2. Use an RA-enabled [RiptOPL build](https://nathanneurotic.github.io/RiptOPL/retroachievements.html). Enable telemetry and select xeRAbora. Set the RA client address to the **gameplay** PC. Confirm per-game RA is enabled. Restart RiptOPL after replacing files so an in-memory watchlist cannot mask the update.
3. Check the launch path below. If using the [NULD workaround](#nuld-mappings), install the mappings while the gameplay companion is stopped.
4. Start the signed-in gameplay companion, normally on UDP 18194. Launch the game directly. Verify the correct title and incoming snapshots in the gameplay UI. A menu badge alone does not establish telemetry.

| Launch path | What to expect |
| --- | --- |
| Native OPL core, internal exFAT or SMB | Use the library's own `RA/`. The core sends the saved hash periodically via `RAI1`. No mapping export is needed. |
| Native core, UDPFS Files, UDPFS block or UDPBD | The transport owns the network adapter. This core cannot stream RA telemetry in these modes. CF also has a native telemetry restriction. |
| UDPFS through NULD / Neutrino | Use the RA-capable ORBIT kit, a static PS2 IP and a reachable gameplay peer. The runtime needs `ORBIT-RA.txt`, `modules/raagent.irx` and writable handoff configuration. Check image identification below. |
| Other NULD launches | The same direct-only handoff applies. HD Loader / APA launches remain untracked. |

RiptOPL places only the header and direct reads in the NULD runtime copy of the watchlist. More than **1,216 direct bytes** prevents tracked launch. Pointer chains are omitted, so chain-dependent achievements cannot be relied upon. The CLI warns and preserves the complete native list, including its `RAH1` hash trailer. Passing the hash separately leaves these limits and transport restrictions in place.

### How the gameplay companion identifies a disc

Snapshots carry a serial that multiple revisions can share. The loader can identify the image with a launch-time `RAQ1` request. An in-game agent can also send [periodic `RAI1` messages](https://github.com/hacan359/xerabora/blob/v2.6.0/protocol/PROTOCOL.md#which-game-is-running), allowing a companion that restarts mid-game to recover the identity. A launch request alone cannot do that.

- **Native RiptOPL** [passes the saved hash](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/app/host.cpp#L280-L284) to its [in-game sender](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/modules/network/raudp/raudp.c#L1300), which sends `RAI1` once a second.
- **Standalone NULD v1.4** [requests the watchlist at launch](https://github.com/danielnuld/nuld/blob/v1.4/src/ra.c#L130-L157) using [`RAQ1`](https://github.com/danielnuld/nuld/blob/v1.4/src/achievements_io.c#L154-L189).
- **RiptOPL-RA Beta-5044 with its matching Neutrino kit** uses [NULD v1.4 with a replacement agent](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/third_party/orbit-neutrino/README.md). The loader [reads the validated hash](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/sources/supportbase.cpp#L2161-L2174) and [passes it separately as `hash=`](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/platform/sysneutrino.cpp#L1188-L1192). The [adapted agent](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/third_party/orbit-neutrino/raagent/main.c#L143-L212) sends periodic unsigned `RAI1` after the first coherent snapshot. Try this combination without exporting mappings. See [hardware acceptance](#hardware-acceptance) for the versions tested.
- **Older RiptOPL kits with the stock NULD v1.4 agent** bypass NULD's standalone launcher. A saved list [skips the automatic support query](https://github.com/NathanNeurotic/RiptOPL/blob/17957e31fa126fc1b6bb7c9c8468ca30d24499cf/src/sources/supportbase.cpp#L3436-L3450). The [older handoff](https://github.com/NathanNeurotic/RiptOPL/blob/17957e31fa126fc1b6bb7c9c8468ca30d24499cf/src/platform/sysneutrino.cpp#L1178-L1184) supplies no separate hash and the [stock agent](https://github.com/danielnuld/nuld/blob/v1.4/third_party/neutrino-igr/raagent/src/main.c#L139-L185) sends no periodic `RAI1`. A fresh gameplay companion can receive snapshots without knowing which set to load.

## NULD mappings

**Temporary workaround for softcore only.** Use `--export-games` for older kits only if the gameplay companion still loads the internal `games` file. As the [xeRAbora maintainer explains](https://github.com/hacan359/xerabora/issues/30#issuecomment-7656194343), saved mappings are unsigned client state outside the identification protocol. Neither a mapping nor the adapted agent's unsigned `RAI1` establishes hardcore eligibility. [xeRAbora v2.6.0](https://github.com/hacan359/xerabora/blob/v2.6.0/protocol/PROTOCOL.md#which-game-is-running) requires signed console identification including the agent version for hardcore.

[xeRAbora v2.6.0 deprecated both `games` and `--game`](https://github.com/hacan359/xerabora/releases/tag/v2.6.0). It still loads saved mappings. Upstream plans to remove both in the next major release. **Verify gameplay compatibility before upgrading.** The CLI cannot infer it from an offline file. If the gameplay companion no longer reads mappings, use a loader and agent that communicate the image identity directly.

The batch instance also remembers attempted queries for unsupported images. Export only verified pairs with the CLI instead of copying its internal table.

1. **Stop the gameplay instance** and back up its `games` file. For an existing deployment, start with a copy of that file. For a fresh installation, use a new path. Keep it outside `RA/`.
2. Merge into the copy. This can be combined with the first generation run.

```sh
uv run --locked ript-ra-watchlists --root /mnt/opl --export-games ~/games
```

```powershell
uv run --locked ript-ra-watchlists --root 'E:\' --export-games "$HOME\games"
```

3. Review the summary. Unrelated lines survive unchanged. Identical pairs are skipped. A conflicting serial keeps its old mapping and is reported. Resolve it before playing that revision. Malformed or internally conflicting input blocks the merge. If there were no additions, no new file is created.
4. Install the merged copy as `games` in the stopped gameplay configuration, preserving the service account's ownership and permissions. Restart the gameplay instance. For a bind-mounted configuration with suitable permissions you can pass the actual stopped file directly.

| Gameplay environment | Path |
| --- | --- |
| Published container | `/config/xerabora/games` inside the container, typically `./config/xerabora/games` on a bind-mounted host |
| Linux native | `$XDG_CONFIG_HOME/xerabora/games` or `~/.config/xerabora/games` |
| Windows native | `%LOCALAPPDATA%\xerabora\games` |

**Avoid `--game` on xeRAbora v2.5.0.** Its startup ordering can truncate previously saved mappings before loading them ([issue #30](https://github.com/hacan359/xerabora/issues/30)). [v2.6.0 fixes the merge order](https://github.com/hacan359/xerabora/blob/v2.6.0/client/src/console.c#L46-L143). This utility uses only the offline merge and will not integrate the deprecated option.

### When the workaround can retire

The matching RiptOPL loader and adapted agent now implement the hash handoff in source. Keep export available for older kits until [physical-console testing](#hardware-acceptance) verifies correct identification, sustained tracking and mid-game restart recovery on the supported loader and runtime with a gameplay companion that has no saved mappings.

## Results and troubleshooting

| Exit | Meaning |
| --- | --- |
| 0 | Completed, including duplicates, known unsupported images, wrong dumps, games without a set or NULD warnings |
| 1 | Partial failure, conflict, unreadable image, unverified legacy file, rejected transfer, capacity limit, or storage error |
| 2 | Invalid arguments, library layout or mapping destination |
| 3 | Companion unavailable or unsafe, login required or repeated service failures |
| 4 | Incompatible companion or missing native dependency |
| 130 | Interrupted |

- **Conflicts** — RiptOPL looks up one filename per startup. Different revisions sharing a startup cannot safely coexist under that name. A legacy filename prefix that disagrees with `BOOT2` also blocks publication. Review both discs and any existing watchlist before choosing one revision. The CLI never reorganizes images.
- **Existing files** — The loader prefers a matching in-memory list, then `RA/<startup>.wl` and `.WL` under the launch prefix. A connected SMB share can supply a badge or receive an extra manual-check copy. Do not rely on it as a launch fallback. The CLI preserves a sole uppercase extension and reports ambiguous names. Review hashless files before explicitly refreshing. Structurally broken files are candidates for regeneration.
- **NULD snapshots arrive but the game is unknown** — Check that the loader and `modules/raagent.irx` came from the same RA kit. Updating only the loader can leave the stock agent in place. For older kits, confirm the gameplay version reads `games` and the installed serial and hash match `--verbose`. Refreshing the list on the batch PC cannot teach the separate gameplay instance which disc is running. If no snapshots arrive, check the transport, runtime, static IP and direct-read limit first.
- **No set, unknown image or unsupported revision** — These reflect distinct explicit server responses. A timeout, authentication error, ambiguous rejection or invalid payload never establishes that a game lacks achievements. Check the companion UI, DNS and Docker service, then rerun. Independent games continue where safe. Three consecutive network or upstream failures stop further requests.
- **Storage failure** — Check free space, permissions and share semantics. Writes use a same-directory temporary file, flush, read-back and replacement with a destination change check. Atomicity depends on the filesystem. Avoid concurrent writers. A failed download never replaces a working list.
- **Stopping** — `docker compose stop` pauses the batch service. `docker compose down` removes its containers and network while retaining the private named volume. Avoid `down -v` if you want to keep your login and settings.

## Compatibility details

- The [PS2 hash](https://github.com/RetroAchievements/rcheevos/blob/1376722fa59c223a7e7e79edc978e1c5fb6f74aa/src/hash/rc_hash_disc.c) is MD5 of the case-preserved boot name from `SYSTEM.CNF` followed by the executable contents. The `cdrom0:` prefix, leading backslashes and ISO version suffix are removed. No full-disc scan is needed. This release targets conventional `AAAA_123.45` startups and [RiptOPL's 64 MiB executable limit](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/sources/rahash.cpp). PS1, multi-extent boot paths and nonstandard startup names are unsupported.
- ISO9660 reads use 2,048-byte sectors. ZSO reads page the index and decode individual LZ4 blocks. CHD v5 uses libchdr for individual hunks, including native DVD, CD-encoded DVD and CD data tracks. Cooked and raw Mode 1 and Mode 2 Form 1 are normalized from track one, excluding stored pregaps and hunk padding. Encoding does not identify the original media. No temporary ISO is created.
- [xeRAbora v2.6.0](https://github.com/hacan359/xerabora/blob/v2.6.0/client/src/console.c) performs identification and compilation. The client observes pending replies, uses bounded retries and checks chunk lengths independently of UDP padding. The [RiptOPL reader](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/sources/rawatch.cpp) accepts little-endian `RAWL` v1 with optional `RAN2` or legacy `RANL` pointer nodes. Downloads must end in `RAH1` and the matching 32 hex digits. No extra dataset, hash log or hunt metadata is required for telemetry.
- See [launch and NULD handoff](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/sources/supportbase.cpp), [runtime checks](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/platform/sysneutrino.cpp) and [native transport restrictions](https://github.com/NathanNeurotic/RiptOPL/blob/f372e27bb29ba3a0bb18e77b7af5348ace4afbbb/src/platform/system.cpp).

## Testing

Run from the checkout after installation. Linux fixture generation needs a C compiler and `chdman` with `createdvd` support, for example Ubuntu 24.04's `mame-tools`. It downloads pinned test inputs into `.build/` and compares a synthetic PS2 disc with the upstream rcheevos test vector. Windows can use the same generated `.build/fixtures/` directory. Without it the eight real-tool representation cases skip.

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

[MIT](LICENSE) for this project. Third-party software keeps its own licenses. The build downloads libchdr (BSD-3-Clause) and its bundled dependencies locally. Tests use rcheevos (MIT) and invoke RiptOPL's GPL-licensed `ziso.py` as a separate program. This repository contains no upstream binaries or copied achievement sets.
