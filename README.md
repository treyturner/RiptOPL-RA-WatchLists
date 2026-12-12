# RiptOPL-RA WatchLists

Prepare RetroAchievements watchlists on a PC so RiptOPL-RA can load them at launch without a manual **RA: Check Game Support** for each PS2 game. The CLI reads one mounted library, asks a dedicated xeRAbora instance to compile the lists, and saves them under `RA/` in that library.

**Using UDPFS or Neutrino?** Read [Console setup](#console-setup) and [NULD mappings](#nuld-mappings) before launching. The NULD handoff drops the image hash. Your gameplay companion needs a separate mapping.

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

```sh
docker compose up -d --wait
```

Open [Settings on the local web UI](http://127.0.0.1:28280/), sign in to RetroAchievements, and save your [Web API key](https://retroachievements.org/settings). Use a private, trusted Docker host. The CLI verifies login. The basic identification path works without a Web API key in the synthetic test. Keep tokens, keys, passwords and personal settings in xeRAbora. Never enter them on the command line or commit them.

Compose uses the [published xeRAbora image](https://github.com/treyturner/docker-xeRAbora) at `ghcr.io/treyturner/xerabora:v2.5.0` pinned by digest, the bundled HTTP healthcheck and a dedicated named volume at `/config` for UID/GID 10001. Your library stays on the host. No image build or library mount is involved.

| On this PC | In the companion | Purpose |
| --- | --- | --- |
| `127.0.0.1:28194/udp` | `18194/udp` | Unicast discovery and watchlist transfer |
| `127.0.0.1:28280/tcp` | `18281/tcp` → `127.0.0.1:18280` | Settings and status through a loopback relay |

The relay shares the server's network namespace because xeRAbora accepts settings changes only from IPv4 loopback. The UDP client asks for replies to the packet source with `0.0.0.0 0`, so Docker's return path handles address translation. Use the supplied project name, volume, ports and images. Keep both host bindings private.

**Keep the batch companion separate from the one used by the PS2.** A support query can change xeRAbora's current game, learned serial mappings and caches. Do not point this instance at a gameplay volume or connect a console to it. There is no live-host override. A separate gameplay service can remain up during generation if it uses separate storage and ports. Stop it before updating its `games` file.

Before discovery the CLI checks the local Compose services, version, login, console and hardcore state. It enables and verifies **Test Mode**, which uses spectator and encore modes in v2.5.0. It checks again before each identification packet and stops network work if safety checks fail. Run one batch at a time and leave the UI settings alone until it finishes. Test Mode remains enabled until changed or the service restarts. This still requires access to RetroAchievements to look up games. The CLI sends only `RAP1`, `RAQ1` and `RAG1`. It sends no telemetry, achievements, executable checksums or patch flags.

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
| `--export-games FILE` | Merge verified serial/hash pairs into a staging file or a stopped gameplay companion's mapping file. Its parent must exist. |

The tool inventories the library first, then requests one list per unique identity. Normal runs skip matching files. Existing verified files can supply mappings offline. Hashing repeats on later runs so changes to the executable are detected even if the filename stays the same. There is no persistent CLI cache. xeRAbora itself can reuse its last positive or negative result. To force a fresh server lookup after a set changes, run `docker compose down` followed by `docker compose up -d --wait` before `--refresh`.

## Console setup

1. Finish the run and review conflicts. Flush and safely eject a removable drive before reconnecting it. Ensure network shares let the console or file server read `RA/`.
2. Use an RA-enabled [RiptOPL build](https://nathanneurotic.github.io/RiptOPL/retroachievements.html). Enable telemetry and select xeRAbora. Set the RA client address to the **gameplay** PC. Confirm per-game RA is enabled. Restart RiptOPL after replacing files so an in-memory watchlist cannot mask the update.
3. Start the signed-in gameplay companion, normally on UDP 18194. Launch the game directly. Verify the correct title and incoming snapshots in the gameplay UI. A menu badge alone does not establish telemetry.

| Launch path | What to expect |
| --- | --- |
| Native OPL core, internal exFAT or SMB | Use the library's own `RA/`. The core can send the hash from the list to the gameplay companion using `RAI1`. |
| Native core, UDPFS Files, UDPFS block or UDPBD | The transport owns the network adapter. This core cannot stream RA telemetry in these modes. CF also has a native telemetry restriction. |
| UDPFS through NULD / Neutrino | Use the RA-capable ORBIT kit, a static PS2 IP and a reachable gameplay peer. The runtime needs `ORBIT-RA.txt`, `modules/raagent.irx` and writable handoff configuration. Complete the mapping step below. |
| Other NULD launches | The same direct-only handoff applies. HD Loader / APA launches remain untracked. |

RiptOPL's NULD handoff copies only the header and direct reads. More than **1,216 direct bytes** prevents tracked launch. Pointer chains are omitted, so chain-dependent achievements cannot be relied upon. The CLI warns and preserves the complete native list. Do not change hardcore settings to work around these limitations.

## NULD mappings

For NULD, the gameplay companion must know which RA hash goes with the serial. The batch companion's internal table also contains attempted queries, including unsupported games. Use `--export-games` to take only verified pairs.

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

**Avoid `--game` on xeRAbora v2.5.0.** Its startup ordering can truncate previously saved mappings before loading them ([issue #30](https://github.com/hacan359/xerabora/issues/30)). The offline merge works independently of that option. Any future direct import path needs a verified fixed image and a restart test proving old entries survive.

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
- **No set, unknown image or unsupported revision** — These reflect distinct explicit server responses. A timeout, authentication error, ambiguous rejection or invalid payload never establishes that a game lacks achievements. Check the companion UI, DNS and Docker service, then rerun. Independent games continue where safe. Three consecutive network or upstream failures stop further requests.
- **Storage failure** — Check free space, permissions and share semantics. Writes use a same-directory temporary file, flush, read-back and replacement with a destination change check. Atomicity depends on the filesystem. Avoid concurrent writers. A failed download never replaces a working list.
- **Stopping** — `docker compose stop` pauses the batch service. `docker compose down` removes its containers and network while retaining the private named volume. Avoid `down -v` if you want to keep your login and settings.

## Compatibility details

- The [PS2 hash](https://github.com/RetroAchievements/rcheevos/blob/1376722fa59c223a7e7e79edc978e1c5fb6f74aa/src/hash/rc_hash_disc.c) is MD5 of the case-preserved boot name from `SYSTEM.CNF` followed by the executable contents. The `cdrom0:` prefix, leading backslashes and ISO version suffix are removed. No full-disc scan is needed. This release targets conventional `AAAA_123.45` startups and [RiptOPL's 64 MiB executable limit](https://github.com/NathanNeurotic/RiptOPL/blob/e098e0b1c201f7c6c84b11a374e4daa3ca1531ce/src/sources/rahash.cpp). PS1, multi-extent boot paths and nonstandard startup names are unsupported.
- ISO9660 reads use 2,048-byte sectors. ZSO reads page the index and decode individual LZ4 blocks. CHD v5 uses libchdr for individual hunks, including native DVD, CD-encoded DVD and CD data tracks. Cooked and raw Mode 1 and Mode 2 Form 1 are normalized from track one, excluding stored pregaps and hunk padding. Encoding does not identify the original media. No temporary ISO is created.
- [xeRAbora v2.5.0](https://github.com/hacan359/xerabora/blob/v2.5.0/client/src/console.c) performs identification and compilation. The client observes pending replies, uses bounded retries and checks chunk lengths independently of UDP padding. The [RiptOPL reader](https://github.com/NathanNeurotic/RiptOPL/blob/e098e0b1c201f7c6c84b11a374e4daa3ca1531ce/src/sources/rawatch.cpp) accepts little-endian `RAWL` v1 with optional `RAN2` or legacy `RANL` pointer nodes. Downloads must end in `RAH1` and the matching 32 hex digits. No extra dataset, hash log or hunt metadata is required for telemetry.
- See [launch and NULD handoff](https://github.com/NathanNeurotic/RiptOPL/blob/e098e0b1c201f7c6c84b11a374e4daa3ca1531ce/src/sources/supportbase.cpp), [runtime checks](https://github.com/NathanNeurotic/RiptOPL/blob/e098e0b1c201f7c6c84b11a374e4daa3ca1531ce/src/platform/sysneutrino.cpp) and [native transport restrictions](https://github.com/NathanNeurotic/RiptOPL/blob/e098e0b1c201f7c6c84b11a374e4daa3ca1531ce/src/platform/system.cpp).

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

**Hardware acceptance remains separate.** Use a legally owned supported game with no previous console support check. Generate its list, start from a cold RiptOPL-RA boot and launch directly. Check correct game identity and sustained changing telemetry on the gameplay PC. Repeat for exFAT and SMB with the native core, then UDPFS with the RA kit and a freshly seeded gameplay mapping. Record exact loader, runtime and companion versions, transport and results. Do not commit disc images, lists, credentials, achievement data or personal configuration.

## License

[MIT](LICENSE) for this project. Third-party software keeps its own licenses. The build downloads libchdr (BSD-3-Clause) and its bundled dependencies locally. Tests use rcheevos (MIT) and invoke RiptOPL's GPL-licensed `ziso.py` as a separate program. This repository contains no upstream binaries or copied achievement sets.
