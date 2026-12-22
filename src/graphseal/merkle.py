"""RFC 9162 tree levels, with odd nodes promoted unchanged."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from hashlib import sha256

from .io import uint
from .models import require


def leaf(record: bytes) -> bytes:
    return sha256(b"\x00" + record).digest()


def join(left: bytes, right: bytes) -> bytes:
    return sha256(b"\x01" + left + right).digest()


@dataclass(frozen=True, slots=True)
class Tree:
    levels: tuple[tuple[bytes, ...], ...]

    @classmethod
    def build(cls, records: Iterable[bytes]) -> Tree:
        current = tuple(map(leaf, records))
        levels = [current]
        while len(current) > 1:
            current = tuple(
                join(current[i], current[i + 1]) if i + 1 < len(current) else current[i]
                for i in range(0, len(current), 2)
            )
            levels.append(current)
        return cls(tuple(levels))

    @property
    def root(self) -> bytes:
        return self.levels[-1][0] if self.levels[0] else sha256(b"").digest()

    def path(self, index: int) -> tuple[bytes, ...]:
        require(uint(index) < len(self.levels[0]), "invalid leaf index")
        result = []
        for level in self.levels[:-1]:
            if index ^ 1 < len(level):
                result.append(level[index ^ 1])
            index //= 2
        return tuple(result)

    def replace(self, changes: dict[int, bytes]) -> tuple[Tree, int]:
        """Copy levels, hashing each affected parent at most once."""
        if not changes:
            return self, 0
        level = list(self.levels[0])
        for i, record in changes.items():
            require(uint(i) < len(level), "invalid leaf index")
            level[i] = leaf(record)
        updated = [tuple(level)]
        affected = set(changes)
        count = len(affected)
        for original in self.levels[1:]:
            parent = list(original)
            affected = {i // 2 for i in affected}
            for i in affected:
                if 2 * i + 1 < len(level):
                    parent[i] = join(level[2 * i], level[2 * i + 1])
                    count += 1
                else:
                    parent[i] = level[2 * i]
            updated.append(tuple(parent))
            level = parent
        return Tree(tuple(updated)), count


def trace(record: bytes, index: int, size: int, siblings: Sequence[bytes]) -> list[bytes]:
    require(uint(index) < uint(size, 1) and len(siblings) <= 53, "invalid proof bounds")
    hashes = [leaf(record)]
    consumed = 0
    while size > 1:
        if index ^ 1 < size:
            require(consumed < len(siblings), "missing sibling")
            s = siblings[consumed]
            require(type(s) is bytes and len(s) == 32, "invalid sibling digest")
            hashes.append(join(s, hashes[-1]) if index % 2 else join(hashes[-1], s))
            consumed += 1
        index //= 2
        size = (size + 1) // 2
    require(consumed == len(siblings), "extra sibling")
    return hashes
