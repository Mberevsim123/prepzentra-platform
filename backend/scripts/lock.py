"""Pin every backend package, direct and indirect, to an exact version and to the fingerprints of its files.

  python scripts/lock.py --upgrade   newest compatible versions: rewrites pyproject.toml and both lock files
  python scripts/lock.py             same versions as pyproject.toml, fresh indirect ones
  python scripts/lock.py --check     fail if pyproject.toml and the lock files disagree (used by CI, no network)

requirements.lock is what production installs; requirements-dev.lock adds the test tools. pip refuses any file whose
fingerprint differs. Versions are resolved for the production image: Linux x86-64, Python 3.12.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "pyproject.toml"
LOCKS = {"requirements.lock": False, "requirements-dev.lock": True}
HEADER = "# Written by scripts/lock.py. Do not edit by hand.\n"


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.split("[")[0]).lower()


def direct(dev: bool) -> list[str]:
    project = tomllib.loads(PROJECT.read_text())["project"]
    return project["dependencies"] + (project["optional-dependencies"]["dev"] if dev else [])


def resolve(requirements: list[str], constraints: dict[str, str]) -> dict[str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        report, pins = Path(tmp, "report.json"), Path(tmp, "constraints.txt")
        pins.write_text("\n".join(f"{n}=={v}" for n, v in constraints.items()))
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--dry-run",  # noqa: S603 - names from pyproject.toml
                        "--ignore-installed",
                        "--disable-pip-version-check", "--only-binary=:all:", "--platform", "manylinux_2_28_x86_64",
                        "--platform", "manylinux2014_x86_64", "--python-version", "3.12", "--implementation", "cp",
                        "--target", str(Path(tmp, "t")), "--report", str(report), "-c", str(pins), *requirements], check=True)
        return {norm(i["metadata"]["name"]): i["metadata"]["version"] for i in json.loads(report.read_text())["install"]}


def fingerprints(item: tuple[str, str]) -> str:
    name, version = item
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as r:
        files = json.load(r)["urls"]
    hashes = sorted({f["digests"]["sha256"] for f in files if not f["yanked"]})
    if not hashes:
        raise SystemExit(f"{name} {version} has been withdrawn")
    return f"{name}=={version} \\\n" + " \\\n".join(f"    --hash=sha256:{h}" for h in hashes) + "\n"


def locked(name: str) -> dict[str, str]:
    return dict(re.findall(r"^([a-z0-9-]+)==([^\s\\]+)", (ROOT / name).read_text(), re.M))


def check() -> None:
    wrong = [f"{file}: {req}" for file, dev in LOCKS.items() for req in direct(dev)
             if locked(file).get(norm(req.split("==")[0])) != req.split("==")[1]]
    runtime, dev = (locked(f) for f in LOCKS)
    wrong += [f"requirements-dev.lock: {n}" for n, v in runtime.items() if dev.get(n) != v]
    if wrong:
        raise SystemExit("lock files are out of date, run python scripts/lock.py:\n" + "\n".join(wrong))
    print(f"locks match: {len(runtime)} packages in production, {len(dev)} with test tools")


def main() -> None:
    if "--check" in sys.argv:
        return check()
    upgrade = "--upgrade" in sys.argv
    wanted = [r.split("==")[0] if upgrade else r for r in direct(dev=True)]
    everything = resolve(wanted, {})
    if upgrade:
        text = re.sub(r'"([A-Za-z0-9_.-]+(?:\[[a-z]+\])?)==[^"]+"', lambda m: f'"{m[1]}=={everything[norm(m[1])]}"', PROJECT.read_text())
        PROJECT.write_text(text)
    runtime = resolve(direct(dev=False), everything)
    with ThreadPoolExecutor(8) as pool:
        entries = dict(zip(everything, pool.map(fingerprints, everything.items()), strict=True))
    for file, dev in LOCKS.items():
        names = sorted(everything if dev else runtime)
        (ROOT / file).write_text(HEADER + "".join(entries[n] for n in names))
    check()


if __name__ == "__main__":
    main()
