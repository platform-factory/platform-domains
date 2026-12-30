"""Domains, service names and the starters. No network or credentials needed."""

from dataclasses import dataclass
from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples/registry"
API = "platform.thecloudgeek.io/v1alpha1"
SLUG = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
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
# A path in platform-config, such as reference@1. platform-apps checks that it exists.
PATH_VERSION = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*@[1-9][0-9]{0,3}")
# Helm reads some of these as true or false. A service's name is a key in its platform-apps file.
YAML_WORDS = ("y", "n", "yes", "no", "on", "off", "true", "false", "null")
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


def path_for(environments, catalog):
    """The first path whose every environment the domain may use, or None."""
    fits = (p for p, stages in catalog["paths"].items() if set(stages) <= set(environments))
    return next(fits, None)


@dataclass(frozen=True)
class Request:
    domain: str
    name: str
    template: str
    team: str
    profile: str
    organization: str
    environments: tuple
    path: str | None


def document(domain, name, template, catalog, profile=None):
    require(slug(template) in catalog["templates"], "Unapproved template")
    # platform-apps refuses the same names. Argo CD uses <domain>-<service> as a Helm
    # release name, which stops at 53 characters.
    require(
        len(slug(name)) <= 40
        and name not in (slug(domain), "default", *YAML_WORDS)
        and len(f"{domain}-{name}") <= 53,
        "Use at most 40 characters for a service, 53 for <domain>-<service>, "
        "and not default, the domain's own name or a word like yes or no",
    )
    starter = catalog["templates"][template]
    if "profiles" in starter:
        require(
            isinstance(profile, str) and profile in starter["profiles"],
            "Choose an approved container profile",
        )
    else:
        require(profile is None or profile == starter["type"], "Template profile mismatch")
        profile = starter["type"]
    return {
        "apiVersion": API,
        "kind": "Workload",
        "metadata": {"name": name},
        "spec": {
            "domain": domain,
            "template": template,
            "type": profile,
        },
    }


def validate(domain, name, obj, domain_record, catalog):
    team = team_for(domain, domain_record, catalog)
    fields(obj, "apiVersion", "kind", "metadata", "spec")
    fields(obj["spec"], "domain", "template", "type")
    template = obj["spec"]["template"]
    require(
        obj == document(domain, name, template, catalog, obj["spec"]["type"]),
        "Workload does not match its name, domain or approved template",
    )
    return Request(
        domain,
        name,
        template,
        team,
        obj["spec"]["type"],
        slug(catalog["organization"]),
        tuple(domain_record["environments"]),
        path_for(domain_record["environments"], catalog),
    )


def inventory(root):
    catalog = read(root / "catalog.yaml")
    require(isinstance(catalog.get("paths"), dict), "Name at least one path in catalog.yaml")
    for path, stages in catalog["paths"].items():
        require(
            isinstance(path, str) and PATH_VERSION.fullmatch(path),
            f"Write the path {path} like reference@1",
        )
        require(
            isinstance(stages, list) and stages and set(stages) <= set(catalog["environments"]),
            f"The path {path} needs environments from catalog.yaml",
        )
    directory = root / "domains"
    require(
        directory.is_dir() and not directory.is_symlink(), "Missing or unsafe domains directory"
    )
    domains = {}
    for folder in sorted(directory.iterdir()):
        require(folder.is_dir() and not folder.is_symlink(), f"Invalid directory {folder}")
        domain = slug(folder.name)
        record = read(folder / "domain.yaml")
        team_for(domain, record, catalog)
        # Nothing reads this folder any more. A file added here would do nothing, silently.
        require(
            not (folder / "workloads").exists(),
            f"domains/{domain}/workloads: services are listed in platform-apps",
        )
        domains[domain] = record
    return catalog, domains


def request(root, domain, name, template, profile=None):
    """What a new service would be, checked against the domain and the starters."""
    catalog, domains = inventory(root)
    require(slug(domain) in domains, f"Unknown domain {domain}")
    obj = document(domain, name, template, catalog, profile)
    service = validate(domain, name, obj, domains[domain], catalog)
    # platform-apps would refuse the file, after the repository already exists.
    require(
        service.path,
        f"No path in catalog.yaml stays inside the environments of {domain}: "
        + ", ".join(service.environments),
    )
    return service


def named(relative, req):
    """Where a starter's file goes in the new repository. Each workload has its own folder."""
    return relative.replace("__WORKLOAD__", req.name)


def scaffold(req, root=ROOT):
    """The starter's files with every blank filled, as {path: text}."""
    folder = root / "templates" / req.template
    require(folder.is_dir() and not folder.is_symlink(), "Missing trusted template")
    files = {}
    for path in sorted(folder.rglob("*")):
        require(not path.is_symlink(), f"Template link rejected: {path}")
        if path.is_file():
            body = path.read_text(encoding="utf-8")
            name = named(path.relative_to(folder).as_posix(), req)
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
            # A blank nobody filled must not reach a new repository.
            require(
                not PLACEHOLDER.search(body),
                f"Unfilled placeholder in {req.template}/{name} for {req.profile}",
            )
            files[name] = body
    require("workload.yaml" in files, "Incomplete template")
    if ".github/CODEOWNERS" in files:
        org = req.organization
        files[".github/CODEOWNERS"] = f"* @{org}/{slug(req.team)}\n/.github/ @{org}/platform\n"
    from .build import validate as validate_build

    validate_build(parse(files["workload.yaml"]), req)
    return files


def check_starters(catalog):
    """Fill every starter in the catalogue for every profile it offers."""
    entries = catalog["templates"]
    require(isinstance(entries, dict) and entries, "Missing approved templates")
    organization = slug(catalog["organization"])
    for template, record in entries.items():
        slug(template)
        if template == "container":
            fields(record, "profiles")
            profiles = record["profiles"]
            require(
                isinstance(profiles, list)
                and profiles
                and all(slug(profile) for profile in profiles)
                and len(set(profiles)) == len(profiles),
                "Choose distinct container profiles",
            )
        else:
            fields(record, "type")
            profiles = [slug(record["type"])]
        for profile in profiles:
            scaffold(
                Request("example", "starter-check", template, "team", profile, organization, (), None)
            )
