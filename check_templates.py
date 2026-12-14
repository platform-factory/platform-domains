"""Compare exact template paths, content and executable bits before a coordinated upgrade."""

import hashlib
import json

from registry.model import ROOT, require


def tree(folder):
    result = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder)
        if name.parts[0] == ".git":
            continue
        require(not path.is_symlink(), f"Link in template: {name}")
        if path.is_file():
            result[name.as_posix()] = [
                path.stat().st_mode & 0o111,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            ]
    require("workload.yaml" in result, "Missing workload declaration")
    return result


def compare():
    for name in ("container", "dotnet-webapi"):
        expected = tree(ROOT / "templates" / name)
        actual = tree(ROOT.parent / ("template-" + name))
        changed = sorted(
            k
            for k in expected.keys() | actual.keys()
            if actual.get(k) != expected.get(k)
        )
        require(not changed, f"{name} template drift: {changed}")
        print(
            name,
            len(actual),
            "files match",
            hashlib.sha256(json.dumps(actual).encode()).hexdigest(),
        )


if __name__ == "__main__":
    compare()
