"""Version 1 of the build declaration. platform-apps decides where a service runs."""

import json
from pathlib import Path

from .model import fields, require, slug

SUPPORTED = json.loads(Path(__file__).with_name("build-v1.json").read_text())


def validate(workload, request=None):
    fields(workload, "name", "domain", "runtime", "build", "dependencies")
    slug(workload["name"])
    slug(workload["domain"])
    require(
        isinstance(workload["dependencies"], list), "Expected a list of dependencies"
    )
    if request is not None:
        require(
            (workload["name"], workload["domain"], workload["runtime"])
            == (request.name, request.domain, request.profile),
            "Build declaration differs from the service it was made for",
        )
    build = workload["build"]
    fields(build, "language", "version")
    language, version = build["language"], build["version"]
    require(
        isinstance(language, str)
        and isinstance(version, str)
        and workload["runtime"] in SUPPORTED.get(language, {}).get(version, ()),
        "Unsupported build language, quoted version or runtime profile",
    )
    return {"language": language, "version": version, "profile": workload["runtime"]}
