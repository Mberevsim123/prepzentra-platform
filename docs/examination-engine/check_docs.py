"""Check local links and trailing whitespace in the examination-engine Markdown files.

Run from the repository root: python3 docs/examination-engine/check_docs.py
External URLs, Markdown anchors and the truth of document claims are not checked.
"""

import re
from pathlib import Path
from urllib.parse import unquote


def main() -> int:
    directory = Path(__file__).resolve().parent
    files = sorted(directory.glob("*.md"))
    errors = []
    for path in files:
        contents = path.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)]+)\)", contents):
            if "://" in target or target.startswith("#"):
                continue
            local_path = unquote(target.split("#", 1)[0])
            if not (path.parent / local_path).exists():
                errors.append(f"{path.name}: missing local link {target}")
        for number, line in enumerate(contents.splitlines(), 1):
            if line.rstrip() != line:
                errors.append(f"{path.name}:{number}: trailing whitespace")
    if errors:
        print("\n".join(errors))
        return 1
    print(f"Validated local links and whitespace in {len(files)} documents.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
