# RiptOPL-RA WatchLists

Generate RetroAchievements watchlists on your PC so you can launch PS2 games in RiptOPL-RA without running **RA: Check Game Support** for each one. The CLI reads images from one mounted OPL library, asks a private xeRAbora instance to compile the lists, and saves them in the library’s `RA/` folder. Game images stay read-only.

## Install

Use 64-bit Windows or Linux with Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and local Docker with Compose v2 or later. On Windows, use Docker Desktop in Linux containers mode. uv can install Python 3.12–3.14.

```sh
git clone https://github.com/treyturner/RiptOPL-RA-WatchLists.git
cd RiptOPL-RA-WatchLists
uv sync --locked
```

**For CHD files only**, install CMake and a C compiler (Ubuntu `build-essential cmake` or Visual Studio Build Tools with Desktop development with C++ and the Windows SDK). Then run `uv run --locked python tools/build_libchdr.py`.

Start the dedicated batch companion from the checkout.

```sh
docker compose up -d --wait
```

Open the [local settings page](http://127.0.0.1:28280/), sign in to RetroAchievements and save your [Web API key](https://retroachievements.org/settings). The CLI verifies Test Mode before requesting lists. Keep this instance and its configuration separate from the companion used by your console. No library mount is needed in Docker.

## Usage

Point `--root` at the folder containing `CD/`, `DVD/` or both. Only ISO, ZSO and CHD files directly inside those folders are scanned. A mounted drive, network share or local UDPFS export works.

**Linux**

```sh
uv run --locked ript-ra-watchlists --root /mnt/opl --dry-run --verbose
uv run --locked ript-ra-watchlists --root /mnt/opl
uv run --locked ript-ra-watchlists --root /mnt/opl --serial SLUS_203.12 --substring golf --substring tennis --refresh
```

**Windows PowerShell**

```powershell
uv run --locked ript-ra-watchlists --root 'E:\'
uv run --locked ript-ra-watchlists --root 'E:\' --serial SLUS_200.79 --serial SLUS_280.62 --refresh
```

Filters are case-insensitive and additive. The Linux refresh example selects images with serial `SLUS_203.12` **or** filenames containing `golf` **or** `tennis`. Each matching image is selected once. The CLI checks both folders for conflicting startups before writing.

By default, each scan saves `YYYY-MM-DD_HH-mm-ss.csv` in the current directory using local start time. It includes one row per candidate with available hashes, results, reasons and NULD limits.

| Option | Effect |
| --- | --- |
| `--serial CODE` | Select a BOOT2 serial such as `SLUS_200.79`. Repeat to include more serials. |
| `--substring TEXT` | Match literal text anywhere in the filename, including the extension. Repeat to include more titles. |
| `--dry-run` | Preview locally without network requests or writes, including CSV. |
| `--verbose` | Print each recognized startup and RA hash. |
| `--csv FILE` | Choose a .csv path outside `RA/` instead. An existing report at that path is replaced. |
| `--no-csv` | Skip the report. |
| `--refresh` | Request replacements for valid lists and hashless legacy lists. Conflicts stay blocked. |
| `--export-games FILE` | Merge verified mappings into a stopped gameplay companion’s file or staging copy. [Temporary softcore fallback for older NULD kits](docs/IMPLEMENTATION.md#legacy-mapping-export). |

Reruns skip matching watchlists. **Conflicts** list the images and hashes competing for one `RA/<startup>.wl`. The CLI skips all competing images. Choose which to keep in the scanned folders or use separate library roots. Review any existing list before switching revisions.

**No set** means xeRAbora reported no achievements for that image. **Unknown image** means RetroAchievements didn’t recognize its hash. **Unsupported revision** means the set requires another dump. These results don’t establish whether a disc matches Redump.

**NULD** reports each verified list once. *Partial* means pointer reads are omitted. *Unavailable* means the list exceeds 1,216 direct bytes. *No warning* means neither limit applies. The complete watchlist stays intact for native launches.

When finished, run `docker compose down` to keep your login and settings. Enable telemetry in RiptOPL-RA, select the gameplay companion and restart the loader before launching. Use the native core for exFAT or SMB. UDPFS telemetry needs the matching [RiptOPL-RA loader and Neutrino agent](https://github.com/NathanNeurotic/RiptOPL/releases/tag/rolling-ra) and a static PS2 IP.

See [implementation notes](docs/IMPLEMENTATION.md) for validation, exit codes, compatibility and tests.
