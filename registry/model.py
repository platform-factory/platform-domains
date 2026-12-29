"""Declarative registration format. No network or credentials needed."""

from dataclasses import dataclass
from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples/registry"
API = "platform.thecloudgeek.io/v1alpha1"
SLUG = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
PATH = re.compile(r"domains/([^/]+)/workloads/([^/]+)\.yaml")
# Names the clusters refuse for a domain: a platform namespace, a name that would make
# a service's Argo CD Application look like the platform's, or a folder that
# platform-apps uses itself. Keep in step with platform-config _helpers.tpl.
RESERVED = {
    "platform", "argocd", "default", "environments", "kyverno", "gateways", "monitoring",
    "observability", "configconnector-operator-system", "cert-manager",
    "dev", "staging", "prod", "workload", "pf", "edge", "service", "scripts", "tests",
}  # fmt: skip
RESERVED_PREFIXES = (
    "kube-", "gke-", "cnrm-", "istio-", "kgateway-", "platform-",
    "dev-", "staging-", "prod-", "workload-", "pf-", "edge-", "service-",
)  # fmt: skip
PLACEHOLDER = re.compile(r"__[A-Z][A-Z0-9_]*__")
# What each profile adds to a starter's values.yaml. The chart refuses a missing
# setting, and one that belongs to another profile.
PROFILE_SETTINGS = {
    "http": ["replicas: 1"],
    "worker": ["replicas: 1"],
    "job": ["backoffLimit: 1", "activeDeadlineSeconds: 300"],
    "cronjob": [
        "# A placeholder, 02:00 every day. Change it before the first release.",
        'schedule: "0 2 * * *"',
        "backoffLimit: 1",
        "activeDeadlineSeconds: 300",
    ],
}


class Rejected(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Rejected(message)


def slug(value):
    require(
        isinstance(value, str) and len(value) <= 63 and SLUG.fullmatch(value),
        f"Invalid name {value!r}. Use a lowercase slug starting with a letter, up to 63 characters.",
    )
    return value


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = [self.construct_scalar(k) for k, _ in node.value]
        require(len(keys) == len(set(keys)), "Duplicate YAML key")
        return super().construct_mapping(node, deep=deep)

    def compose_node(self, parent, index):
        require(not self.check_event(yaml.AliasEvent), "YAML aliases are unsupported")
        return super().compose_node(parent, index)


def parse(contents):
    require(len(contents) <= 16384, "Registration input exceeds 16 KiB")
    obj = yaml.load(contents, Loader=StrictLoader)
    require(isinstance(obj, dict), "Expected a YAML object")
    return obj


def fields(obj, *names):
    require(
        isinstance(obj, dict) and set(obj) == set(names),
        f"Expected exactly these fields: {', '.join(names)}",
    )


def read(path):
    require(path.is_file() and not path.is_symlink(), f"Expected regular file {path}")
    return parse(path.read_bytes())


def team_for(domain, record, catalog):
    fields(record, "name", "ownerGroup", "environments")
    require(record["name"] == slug(domain), "Domain does not match registration path")
    require(domain not in catalog["retiredDomains"], "Domain has retired")
    require(
        len(domain) <= 40 and domain not in RESERVED and not domain.startswith(RESERVED_PREFIXES),
        "Domain name is reserved by the platform, or longer than 40 characters",
    )
    group = slug(record["ownerGroup"])
    require(group in catalog["groups"], f"No approved team for {group}")
    envs = record["environments"]
    require(
        isinstance(envs, list)
        and envs
        and all(isinstance(e, str) and e in catalog["environments"] for e in envs)
        and len(envs) == len(set(envs)),
        "Invalid domain environments",
    )
    return slug(catalog["groups"][group])


@dataclass(frozen=True)
class Request:
    domain: str
    name: str
    template: str
    team: str
    source: str | None
    profile: str

    @property
    def path(self):
        return f"domains/{self.domain}/workloads/{self.name}.yaml"


def document(domain, name, template, catalog, profile=None):
    require(slug(template) in catalog["templates"], "Unapproved template")
    starter = catalog["templates"][template]
    if "profiles" in starter:
        require(
            isinstance(profile, str) and profile in starter["profiles"],
            "Choose an approved container profile",
        )
        require(
            name != domain
            and name != "default"
            and len(slug(name)) <= 40
            and len(slug(domain)) <= 40
            and len(f"{domain}-{name}") <= 63,
            "Name or domain is incompatible with fleet placement",
        )
    else:
        require(profile is None or profile == starter["type"], "Template profile mismatch")
        # The workload chart refuses a longer name.
        require(len(slug(name)) <= 40, "Use a workload name of at most 40 characters")
        profile = starter["type"]
    return {
        "apiVersion": API,
        "kind": "Workload",
        "metadata": {"name": slug(name)},
        "spec": {
            "domain": slug(domain),
            "template": template,
            "type": profile,
        },
    }


def validate(path, obj, domain_record, catalog):
    match = PATH.fullmatch(path)
    require(match, f"Invalid registration path {path}")
    domain, name = match.groups()
    team = team_for(domain, domain_record, catalog)
    fields(obj, "apiVersion", "kind", "metadata", "spec")
    fields(obj["spec"], "domain", "template", "type")
    template = obj["spec"]["template"]
    require(
        obj == document(domain, name, template, catalog, obj["spec"]["type"]),
        "Registration does not match its filename, domain or approved template",
    )
    require(name not in catalog["retiredWorkloads"], "Workload name is retired")
    source = catalog["templates"][template]["repository"]
    if source is not None or template != "container":
        source = slug(source)
    return Request(
        domain,
        name,
        template,
        team,
        source,
        obj["spec"]["type"],
    )


def inventory(root):
    catalog = read(root / "catalog.yaml")
    directory = root / "domains"
    require(
        directory.is_dir() and not directory.is_symlink(), "Missing or unsafe domains directory"
    )
    names = set()
    domains = {}
    for folder in sorted(directory.iterdir()):
        require(folder.is_dir() and not folder.is_symlink(), f"Invalid directory {folder}")
        domain = slug(folder.name)
        record = read(folder / "domain.yaml")
        team_for(domain, record, catalog)
        domains[domain] = record
        registrations = folder / "workloads"
        require(not registrations.is_symlink(), f"Unexpected link {registrations}")
        if registrations.exists():
            for path in sorted(registrations.iterdir()):
                req = validate(path.relative_to(root).as_posix(), read(path), record, catalog)
                require(req.name not in names, f"Duplicate workload {req.name}")
                names.add(req.name)
    return catalog, domains, names


def propose(root, domain, name, template, write=True, *, profile=None):
    catalog, domains, names = inventory(root)
    require(slug(domain) in domains, f"Unknown domain {domain}")
    require(name not in names, f"Already registered: {name}")
    obj = document(domain, name, template, catalog, profile)
    req = validate(f"domains/{domain}/workloads/{name}.yaml", obj, domains[domain], catalog)
    body = yaml.safe_dump(obj, sort_keys=False)
    if write:
        path = root / req.path
        path.parent.mkdir(exist_ok=True)
        with path.open("x", encoding="utf-8") as f:
            f.write(body)
    return req, body


def scaffold(req, root=ROOT, render=True, *, organization="platform-factory"):
    folder = root / "templates" / req.template
    require(folder.is_dir() and not folder.is_symlink(), "Missing trusted template")
    files = {}
    for path in sorted(folder.rglob("*")):
        require(not path.is_symlink(), f"Template link rejected: {path}")
        if path.is_file():
            body = path.read_text(encoding="utf-8")
            name = path.relative_to(folder).as_posix()
            if render:
                settings = PROFILE_SETTINGS.get(req.profile)
                if settings:
                    block = "".join(f"  {line}\n" for line in settings)
                    # A whole line only, so a wrongly indented blank is refused below.
                    body = body.replace("\n  __PROFILE_SETTINGS__\n", "\n" + block)
                body = (
                    body.replace("__WORKLOAD__", req.name)
                    .replace("__DOMAIN__", req.domain)
                    .replace("__PROFILE__", req.profile)
                )
                # A blank nobody filled must not reach a created repository.
                require(
                    not PLACEHOLDER.search(body),
                    f"Unfilled placeholder in {req.template}/{name} for {req.profile}",
                )
            files[name] = body
    require("workload.yaml" in files, "Incomplete template")
    if render:
        if ".github/CODEOWNERS" in files:
            org = slug(organization)
            files[".github/CODEOWNERS"] = (
                f"* @{org}/{slug(req.team)}\n/.github/ @{org}/platform\n"
            )
        from .build import validate as validate_build

        validate_build(parse(files["workload.yaml"]), req)
    return files


def check_starters(catalog):
    """Render every profile in the active catalogue, even before the first request."""
    entries = catalog["templates"]
    require(isinstance(entries, dict) and entries, "Missing approved templates")
    for template, record in entries.items():
        slug(template)
        source = record["repository"]
        if source is not None or template != "container":
            slug(source)
        if template == "container":
            fields(record, "repository", "profiles")
            profiles = record["profiles"]
            require(
                isinstance(profiles, list)
                and profiles
                and all(slug(profile) for profile in profiles)
                and len(set(profiles)) == len(profiles),
                "Choose distinct container profiles",
            )
        else:
            fields(record, "repository", "type")
            profiles = [slug(record["type"])]
        for profile in profiles:
            scaffold(Request("example", "starter-check", template, "team", source, profile))
