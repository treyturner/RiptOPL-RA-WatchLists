"""Logical, byte-addressable, read-only sector views."""

import os
from typing import BinaryIO

SECTOR = 2048
MAX_DISC = 16 * 1024**3


class Unsupported(ValueError):
    """Image does not provide a supported PS2 volume."""


class Iso:
    def __init__(self, file: BinaryIO):
        self.file = file
        self.size = os.fstat(file.fileno()).st_size

    def read_at(self, offset: int, length: int) -> bytes:
        if offset < 0 or length < 0 or offset + length > self.size:
            raise ValueError("read outside image")
        self.file.seek(offset)
        data = self.file.read(length)
        if len(data) != length:
            raise ValueError("short image read")
        return data

    def sector(self, lba: int) -> bytes:
        return self.read_at(lba * SECTOR, SECTOR)

    def valid_volume_size(self, size: int) -> bool:
        return size <= self.size


class BlockImage(Iso):
    def __init__(self, raw: Iso):
        self.raw = raw
        self._last = -1
        self._data = b""

    def block(self, index: int) -> bytes:
        raise NotImplementedError

    def read_at(self, offset: int, length: int) -> bytes:
        if offset < 0 or length < 0 or offset + length > self.size:
            raise ValueError("read outside logical image")
        chunks = []
        while length:
            index, start = divmod(offset, self.block_size)
            if index != self._last:
                self._data = self.block(index)
                self._last = index
            part = self._data[start : start + length]
            if not part:
                raise ValueError("short decoded block")
            chunks.append(part)
            length -= len(part)
            offset += len(part)
        return b"".join(chunks)
