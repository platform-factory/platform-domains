"""Check generated management objects against the platform-management CRD revision."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
from urllib.request import urlopen

import jsonschema
import yaml

from registry.model import read, require
from resources.kcc import GROUPS
from resources.plan import plan
from resources.probe import render


UPSTREAM = (
    "https://raw.githubusercontent.com/GoogleCloudPlatform/k8s-config-connector/"
    "e054b6f9780990ef3e60aa0cd17be8fa964cfdc0/config/crds/resources/"
    "apiextensions.k8s.io_v1_customresourcedefinition_"
)
HASHES = {
    "StorageBucket": "70250a86db6e1206aedf9c059caeec2e011900d3632f4984a6924eb96a773462",
    "IAMPolicyMember": "3857b636b797d04c66d5b8e3ab638ec0671a6c784a2dc4c96817a58573195d29",
    "BigtableTable": "b14741b18723f62433fda1f9c01888f480cb1a4f215dad46371f1acd49b72c1f",
    "SQLDatabase": "2cd87be82b5b1fc0d1b934874d4495a014f602a4b1a92b2974349c6871e81dea",
    "PubSubTopic": "88d20475ebfaf6391c3dbc44d9f103f233e213cd513b39d8b840fd1e42b94007",
    "PubSubSubscription": "4b299cdcd9cd4aadf2a5a9d503d11df9f574d1ff7ed1120bd82c361499c267a9",
}


def strict(schema):
    if schema.get("properties"):
        schema.setdefault("additionalProperties", False)
        for child in schema["properties"].values():
            strict(child)
    if "items" in schema:
        strict(schema["items"])


def validator(kind, cache):
    filename = kind.lower() + "s." + GROUPS[kind] + ".cnrm.cloud.google.com.yaml"
    if cache:
        raw = (cache / filename).read_bytes()
    else:
        with urlopen(UPSTREAM + filename, timeout=20) as response:
            raw = response.read()
    require(hashlib.sha256(raw).hexdigest() == HASHES[kind], f"Invalid CRD digest for {kind}")
    spec = yaml.safe_load(raw)["spec"]
    require(spec["scope"] == "Namespaced" and spec["names"]["kind"] == kind, "Wrong CRD")
    version = next(v for v in spec["versions"] if v["name"] == "v1beta1" and v["served"])
    schema = version["schema"]["openAPIV3Schema"]
    strict(schema)
    return kind, jsonschema.Draft7Validator(schema)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="read CRDs from a local directory")
    args = parser.parse_args()
    examples = Path(__file__).parent / "examples"
    result = plan(
        read(examples / "data-registration.yaml"),
        read(examples / "data.yaml"),
        read(examples / "placement.yaml"),
    )
    docs = result["data"] + result["grants"] + result["withdraw"]
    for phase in ("bucket", "grants", "withdraw", "retire"):
        docs.extend(render("sample", "123456789012", "abcdef012345", phase, True))
    with ThreadPoolExecutor(max_workers=4) as workers:
        schemas = dict(workers.map(lambda kind: validator(kind, args.cache), GROUPS))
    require(set(schemas) == {doc["kind"] for doc in docs}, "Incomplete schema coverage")
    for doc in docs:
        require(
            doc["apiVersion"] == GROUPS[doc["kind"]] + ".cnrm.cloud.google.com/v1beta1",
            "Unexpected resource version",
        )
        schemas[doc["kind"]].validate(doc)
    print(f"{len(docs)} management objects matched {len(schemas)} pinned CRD schemas")


if __name__ == "__main__":
    main()
