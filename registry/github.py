"""GitHub.com adapter for a trusted worker with a short-lived App installation token."""

import base64
import hashlib
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.request import Request as HttpRequest

from .model import PATH, ROOT, parse, read, require, scaffold, slug, validate
from .protection import protection, readers, verify_rules, verify_run
from .provision import approve


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def blob_id(body):
    content = body.encode()
    return hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()


def hashes(files):
    return {name: blob_id(body) for name, body in files.items()}


def review_controls():
    """Return the owner map and validation workflows from the installed worker."""
    owner_map = ROOT / ".github/CODEOWNERS"
    workflows = ROOT / ".github/workflows"
    paths = [owner_map, *sorted(path for path in workflows.rglob("*") if path.is_file())]
    require(
        workflows / "validate.yml" in paths
        and all(path.is_file() and not path.is_symlink() for path in paths),
        "Missing trusted registration controls",
    )
    return hashes({p.relative_to(ROOT).as_posix(): p.read_bytes().decode() for p in paths})


class GitHub:
    def __init__(self, org):
        self.contributions = None
        self.org = slug(org)
        self.registry = f"/repos/{self.org}/platform-domains"
        self.token = os.environ.get("PF_APP_TOKEN")
        require(self.token, "Set PF_APP_TOKEN to an installation token on a trusted worker")
        self.owner_id = self.api(f"/orgs/{self.org}")["id"]

    def api(self, path, method="GET", data=None, missing=False):
        req = HttpRequest(
            "https://api.github.com" + path,
            method=method,
            data=json.dumps(data).encode() if data is not None else None,
            headers={
                "Authorization": "Bearer " + self.token,
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
            },
        )
        try:
            with build_opener(NoRedirects()).open(req, timeout=30) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except HTTPError as exc:
            if missing and exc.code == 404:
                return None
            raise ValueError(f"{method} {path} returned HTTP {exc.code}") from None

    def info(self, repo):
        return self.api(f"/repos/{self.org}/{repo}", missing=True)

    def tree(self, repo, ref):
        result = self.api(f"/repos/{self.org}/{repo}/git/trees/{ref}?recursive=1")
        require(not result["truncated"], "Truncated repository tree")
        files = {}
        for item in result["tree"]:
            if item["type"] != "tree":
                require(item["mode"] in ("100644", "100755"), "Unsupported file mode")
                files[item["path"]] = item["sha"]
        return files

    def membership(self, team, user):
        result = self.api(f"/orgs/{self.org}/teams/{team}/memberships/{user}", missing=True)
        return result is not None and result["state"] == "active"

    def check_run(self, dest, name, head):
        report = self.api(f"{dest}/commits/{head}/check-runs?check_name={name}&filter=latest")
        verify_run(report, name, head)

    def approved_request(self, number):
        source = self.registry
        endpoint = f"{source}/pulls/{number}"
        pr = self.api(endpoint)
        require(
            pr["merged"] is True and pr["base"]["ref"] == "main"
            and type(pr["changed_files"]) is int and pr["changed_files"] == 1,
            "Only single-file registrations merged into main are eligible",
        )
        require(pr["base"]["repo"]["owner"]["id"] == self.owner_id, "Wrong registry owner")
        (change,) = self.api(endpoint + "/files")
        path = change["filename"]
        match = PATH.fullmatch(path)
        require(match and change["status"] == "added", "Expected one new workload declaration")
        domain, name = map(slug, match.groups())
        revision = pr["merge_commit_sha"]
        default = self.api(source + "/branches/main")
        require(default["protected"] is True, "The registry main branch must be protected")
        current = default["commit"]["sha"]
        require(
            all(re.fullmatch("[a-f0-9]{40}", sha) for sha in (pr["head"]["sha"], revision, current)),
            "Expected immutable registry revisions",
        )
        commit = self.api(source + "/commits/" + revision)
        require(
            len(commit["parents"]) in (1, 2)
            and len(commit["files"]) == 1
            and commit["files"][0]["filename"] == path
            and commit["files"][0]["status"] == "added"
            and commit["files"][0]["sha"] == change["sha"],
            "Merged change differs from reviewed registration",
        )
        if current != revision:
            compare = self.api(f"{source}/compare/{revision}...{current}?per_page=1")
            require(compare["status"] == "ahead", "Merge is no longer on main")
        before = self.tree("platform-domains", commit["parents"][0]["sha"])
        after = self.tree("platform-domains", current)
        require(after.get(path) == change["sha"] and path not in before, "Stale registration")
        conflicts = [p for p in after if PATH.fullmatch(p) and p.endswith(f"/{name}.yaml")]
        require(conflicts == [path], "Duplicate workload across domains")
        owner_path = f"domains/{domain}/domain.yaml"
        for field in ("catalog.yaml", owner_path):
            require(
                field in before and after.get(field) == before[field],
                f"Authority changed since registration: {field}",
            )

        def record(sha):
            obj = self.api(f"{source}/git/blobs/{sha}")
            require(obj["encoding"] == "base64" and obj["size"] <= 16384, "Invalid registry blob")
            return parse(base64.b64decode(obj["content"]))

        catalog = record(before["catalog.yaml"])
        require(
            catalog == read(ROOT / "catalog.yaml"), "Worker catalog differs from approved catalog"
        )
        req = validate(path, record(change["sha"]), record(before[owner_path]), catalog)
        require(req.source is not None, "No GitHub template configured for this starter")
        # The registration names a template, not a version. Bind it to the files
        # the reviewer saw, even if main advanced before merge or worker startup.
        reviewed = self.tree("platform-domains", pr["head"]["sha"])
        require(
            reviewed.get(path) == change["sha"]
            and all(reviewed.get(field) == before[field] for field in ("catalog.yaml", owner_path)),
            "Reviewed registration or authority differs from the merge",
        )
        controls = review_controls()
        prefix = f"templates/{req.template}/"
        expected = hashes(scaffold(req, render=False))
        for snapshot in (reviewed, before, after):
            actual = {
                name: sha for name, sha in snapshot.items()
                if name == ".github/CODEOWNERS" or name.startswith(".github/workflows/")
            }
            require(actual == controls, "Registration review controls changed")
            files = {
                name.removeprefix(prefix): sha
                for name, sha in snapshot.items()
                if name.startswith(prefix)
            }
            require(files == expected, "Template differs from reviewed registration")
        reviews = []
        page = 1
        while True:
            batch = self.api(f"{endpoint}/reviews?per_page=100&page={page}")
            reviews.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        reviewer = approve(pr, reviews, req, self.membership)
        self.check_run(source, "registry", pr["head"]["sha"])
        return req, revision, reviewer

    def lookup(self, req):
        repo = self.info(req.name)
        if repo is None:
            return None
        require(
            repo["owner"]["id"] == self.owner_id
            and repo["name"] == req.name
            and repo["private"] is True
            and repo["archived"] is False
            and type(repo["id"]) is int and repo["id"] > 0
            and repo["default_branch"] == "main",
            "Target repository owner, name, privacy, state or default branch differs",
        )
        return repo["id"]

    def preflight(self, req):
        require(req.source is not None, "No GitHub template configured for this starter")
        template = self.info(req.source)
        require(
            template
            and template["is_template"]
            and not template.get("archived", False)
            and template["default_branch"] == "main"
            and template["owner"]["id"] == self.owner_id,
            "Untrusted or missing GitHub template",
        )
        require(
            self.tree(req.source, "main") == hashes(scaffold(req, render=False)),
            "Remote template differs from trusted starter files",
        )
        # Refuse a starter that cannot be filled before a repository exists.
        scaffold(req, organization=self.org)
        self.api(f"/orgs/{self.org}/teams/{req.team}")
        reader = readers(self.contributions, req)
        if reader:
            self.api(f"/orgs/{self.org}/teams/{reader}")

    def create(self, req):
        require(req.source is not None, "No GitHub template configured for this starter")
        repo = self.api(
            f"/repos/{self.org}/{req.source}/generate",
            "POST",
            {"owner": self.org, "name": req.name, "private": True},
        )
        require(
            repo["owner"]["id"] == self.owner_id and repo["name"] == req.name and repo["private"],
            "Creation response does not match request",
        )
        return repo["id"]

    def configure(self, req, repo_id):
        dest = f"/repos/{self.org}/{req.name}"
        head = self.api(dest + "/git/ref/heads/main")["object"]["sha"]
        current = self.tree(req.name, head)
        files = scaffold(req, organization=self.org)
        if current != hashes(files):
            require(
                current == hashes(scaffold(req, render=False)),
                "Generated files changed unexpectedly",
            )
            old = self.api(f"{dest}/git/commits/{head}")
            entries = [
                {"path": path, "mode": "100644", "type": "blob", "content": body}
                for path, body in files.items()
                if current[path] != blob_id(body)
            ]
            tree = self.api(
                dest + "/git/trees", "POST", {"base_tree": old["tree"]["sha"], "tree": entries}
            )
            commit = self.api(
                dest + "/git/commits",
                "POST",
                {
                    "message": f"Initialise {req.domain}/{req.name}",
                    "tree": tree["sha"],
                    "parents": [head],
                },
            )
            require(self.lookup(req) == repo_id, "Repository replaced during setup")
            head = commit["sha"]
            self.api(dest + "/git/refs/heads/main", "PATCH", {"sha": head, "force": False})
        require(
            self.tree(req.name, "main") == hashes(files), "Unexpected content after initialisation"
        )
        require(self.lookup(req) == repo_id, "Repository replaced before access configuration")
        path = dest + "/branches/main/protection"
        existing = self.api(path, missing=True)
        if existing is None:
            self.api(path, "PUT", protection())
        else:
            # A retry cannot replace stricter operator-managed rules.
            verify_rules(existing)
        # New repository CI may still be pending. Leave ready=0 and retry later.
        reader = readers(self.contributions, req)
        for team, permission in ((reader, "pull"), (req.team, "push")):
            if team is None:
                continue
            self.check_run(dest, "verify", head)
            verify_rules(self.api(path))
            require(self.lookup(req) == repo_id, "Repository replaced before team grant")
            require(self.api(dest + "/git/ref/heads/main")["object"]["sha"] == head,
                    "Repository head moved before team grant")
            self.api(f"/orgs/{self.org}/teams/{team}/repos/{self.org}/{req.name}",
                     "PUT", {"permission": permission})
