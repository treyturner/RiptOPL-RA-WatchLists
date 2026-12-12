"""Pinned build and test inputs. Never invoked by the CLI."""

import hashlib
import shutil
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"


def download(name: str, url: str, digest: str) -> Path:
    BUILD.mkdir(exist_ok=True)
    path = BUILD / name
    if not path.exists():
        with urllib.request.urlopen(url, timeout=60) as response, path.open("wb") as output:
            shutil.copyfileobj(response, output)
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise RuntimeError(f"SHA-256 mismatch, remove {path} and retry")
    return path


def source_tree(repo: str, commit: str, digest: str) -> Path:
    name = repo.split("/")[-1] + "-" + commit
    archive = download(
        name + ".tar.gz", f"https://codeload.github.com/{repo}/tar.gz/{commit}", digest
    )
    with tarfile.open(archive) as tar:
        tar.extractall(BUILD, filter="data")
    return BUILD / name
