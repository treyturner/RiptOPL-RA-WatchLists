import struct

import lz4.block

from .iso import MAX_DISC, SECTOR, BlockImage, Iso, Unsupported


class Zso(BlockImage):
    def __init__(self, raw: Iso):
        super().__init__(raw)
        magic, self.table, self.size, self.block_size, version, shift, _ = struct.unpack(
            "<4sIQIBBH", raw.read_at(0, 24)
        )
        if magic not in (b"ZISO", b"ZSO\0") or version not in (0, 1):
            raise Unsupported("unsupported ZSO header")
        if (
            self.table < 24
            or not 17 * SECTOR <= self.size <= MAX_DISC
            or self.size % SECTOR
            or not SECTOR <= self.block_size <= 16 * 1024**2
            or self.block_size % SECTOR
            or shift > 6
        ):
            raise ValueError("invalid ZSO geometry")
        self.shift = shift if magic == b"ZISO" else 0
        self.entries = (self.size + self.block_size - 1) // self.block_size + (magic == b"ZISO")
        self.end = self.table + 4 * self.entries
        if self.end > raw.size:
            raise ValueError("truncated ZSO index")
        self._page = -1

    def entry(self, index):
        page, slot = divmod(index, 1024)
        if self._page != page:
            pos = self.table + page * 4096
            self._index = self.raw.read_at(pos, min(4096, self.end - pos))
            self._page = page
        (word,) = struct.unpack_from("<I", self._index, slot * 4)
        return (word & 0x7FFFFFFF) << self.shift, bool(word >> 31)

    def block(self, index):
        start, plain = self.entry(index)
        end = self.entry(index + 1)[0] if index + 1 < self.entries else self.raw.size
        # ziso.py aligns each starting offset but shifts the final length
        # without padding. Recover only the discarded low bits at EOF.
        if index + 2 == self.entries and 0 < self.raw.size - end < 1 << self.shift:
            end = self.raw.size
        size = min(self.block_size, self.size - index * self.block_size)
        if (
            not self.end <= start < end <= self.raw.size
            or end - start > self.block_size + 65536 + 128
        ):
            raise ValueError("invalid ZSO offset")
        if plain:
            if end - start < size:
                raise ValueError("truncated uncompressed sector")
            return self.raw.read_at(start, size)
        data = self.raw.read_at(start, end - start)
        for pad in range(min(1 << self.shift, len(data))):
            try:
                out = lz4.block.decompress(
                    data[: len(data) - pad], uncompressed_size=self.block_size
                )
            except lz4.block.LZ4BlockError:
                continue
            if len(out) in (size, self.block_size):
                return out[:size]
        raise ValueError("invalid LZ4 sector")
