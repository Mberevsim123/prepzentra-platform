"""Print the test files of one shard: python scripts/test_shard.py INDEX TOTAL. Every file is in exactly one shard."""

from __future__ import annotations

import re
import sys
from pathlib import Path


def shards(total: int) -> list[list[str]]:
    # Tests that use the database cost far more than unit tests; the speed tests get the emptiest shard.
    files = [(len(re.findall(r"^(?:async )?def test_", p.read_text(), re.M)) * (1 if "unit" in p.parts else 6), str(p))
             for p in sorted(Path("tests").rglob("test_*.py"))]
    loads, out = [0] * total, [[] for _ in range(total)]
    for weight, name in sorted(files, reverse=True):
        i = loads.index(min(loads))
        loads[i] += weight
        out[i].append(name)
    return out


if __name__ == "__main__":
    print(" ".join(shards(int(sys.argv[2]))[int(sys.argv[1])]))
