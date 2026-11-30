#!/usr/bin/env python3
"""Find and track official Freesm stable releases through GitHub's API."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BASELINE = json.loads((ROOT / "policy/baseline.json").read_text())
UPSTREAM = "FreesmTeam/FreesmLauncher"
FORK = "GraderGamer2/Freesm-without-launcher-logging"
WORKFLOW = "build-release.yml"
ASSET = "FreesmLauncher-Linux-x86_64.AppImage"
RELEASE_ASSETS = (ASSET, "build-info.json", "freesm-source.tar.gz", "SHA256SUMS")
TAG = re.compile(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA = re.compile(r"[a-f0-9]{40}")
STATE = re.compile(r"<!-- freesm-fork:(\{[^\n]+\}) -->")
BLOCK = "<!-- freesm-blocked:{identity}:{kind}:{fingerprint} -->"


def version(tag):
    match = TAG.fullmatch(tag)
    if not match:
        raise ValueError(f"Expected a stable Freesm version tag, got {tag!r}")
    return tuple(map(int, match.groups()))


class GitHub:
    def __init__(self, token=""):
        self.headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "freesm-fork-release",
        }
        if token:
            self.headers["Authorization"] = f"Bearer {token}"

    def call(self, path, *, data=None, missing=False):
        headers = dict(self.headers)
        payload = None
        if data is not None:
            payload = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        request = Request(f"https://api.github.com{path}", data=payload, headers=headers)
        try:
            with urlopen(request, timeout=25) as response:
                return json.load(response) if response.status != 204 else None
        except HTTPError as error:
            if missing and error.code == 404:
                return None
            raise RuntimeError(f"GitHub API returned HTTP {error.code} for {path}") from error

    def pages(self, path, key=None, **query):
        page = 1
        while True:
            results = self.call(f"{path}?{urlencode(dict(query, per_page=100, page=page))}")
            items = results if key is None else results[key]
            yield from items
            if len(items) < 100:
                break
            page += 1


@dataclass(frozen=True)
class Release:
    id: int
    tag: str
    tag_object: str
    commit: str
    published_at: str
    official_image_bytes: int

    @property
    def identity(self):
        return f"{self.id}:{self.commit}"

    @classmethod
    def from_record(cls, record):
        release = cls(**{key: record[key] for key in cls.__dataclass_fields__})
        version(release.tag)
        if type(release.id) is not int or release.id <= 0:
            raise ValueError("Invalid GitHub release ID")
        if not SHA.fullmatch(release.tag_object) or not SHA.fullmatch(release.commit):
            raise ValueError("Invalid upstream tag or commit SHA")
        return release


def upstream_release(api, tag=None):
    resource = f"tags/{quote(tag, safe='')}" if tag else "latest"
    document = api.call(f"/repos/{UPSTREAM}/releases/{resource}")
    tag = document["tag_name"]
    version(tag)
    if document["draft"] or document["prerelease"] or not document["published_at"]:
        raise ValueError("Upstream did not return a published stable release")
    tag_ref = api.call(f"/repos/{UPSTREAM}/git/ref/tags/{quote(tag, safe='')}")["object"]
    # Modern Freesm stable releases use signed annotated tags. A signature or
    # release format change needs review so an unverified source cannot publish.
    if tag_ref["type"] != "tag":
        raise ValueError("An annotated official upstream tag is required")
    tag_object = api.call(f"/repos/{UPSTREAM}/git/tags/{tag_ref['sha']}")
    if not tag_object["verification"]["verified"] or tag_object["object"]["type"] != "commit" or tag_object["tag"] != tag:
        raise ValueError("The official upstream tag could not be verified")
    commit = tag_object["object"]["sha"]
    official_image = next((asset for asset in document["assets"] if asset["name"] == ASSET), None)
    if official_image is None:
        raise ValueError("The stable release has no official Linux x86-64 comparison asset")
    return Release.from_record({
        "id": document["id"],
        "tag": tag,
        "tag_object": tag_ref["sha"],
        "commit": commit,
        "published_at": document["published_at"],
        "official_image_bytes": official_image["size"],
    })


def fork_release_tag(release, revision):
    if not SHA.fullmatch(revision):
        raise ValueError("Invalid fork revision SHA")
    return f"{release.tag}-fork-{revision[:12]}"


def previous_release(api):
    document = api.call(f"/repos/{FORK}/releases/latest", missing=True)
    if document is None:
        return None
    record = STATE.search(document["body"] or "")
    names = {asset["name"] for asset in document["assets"]}
    if not record or not set(RELEASE_ASSETS) <= names:
        raise ValueError("The latest fork release lacks verified build metadata or required assets")
    previous = Release.from_record(json.loads(record[1]))
    published_tag = document["tag_name"]
    if published_tag != previous.tag and not re.fullmatch(re.escape(previous.tag) + r"-fork-[a-f0-9]{12}", published_tag):
        raise ValueError("The published fork release tag disagrees with its upstream record")
    return previous


def decision(candidate, previous):
    baseline = Release.from_record(BASELINE)
    if (previous is None and candidate.tag == baseline.tag and
            (candidate.id, candidate.tag_object, candidate.commit) != (baseline.id, baseline.tag_object, baseline.commit)):
        raise ValueError("The original Freesm baseline has been retagged or replaced")
    if version(candidate.tag) < version(baseline.tag) or candidate.published_at < baseline.published_at:
        return "older"
    if previous is not None:
        if version(candidate.tag) == version(previous.tag):
            if (candidate.id, candidate.tag_object, candidate.commit) != (previous.id, previous.tag_object, previous.commit):
                raise ValueError("An already published upstream version has changed identity")
            return "published"
        if version(candidate.tag) < version(previous.tag):
            return "older"
    return "new"


def publication_tag(candidate, previous, mode, revision):
    state = decision(candidate, previous)
    if mode == "refresh" and state in {"new", "published"}:
        return fork_release_tag(candidate, revision)
    if mode in {"auto", "retry"} and state == "new":
        return candidate.tag
    raise ValueError(f"Cannot publish upstream {candidate.tag} in {mode} mode with release state {state}")


def reusable_build(api, run_id, branch):
    if not re.fullmatch(r"[1-9][0-9]*", run_id):
        raise ValueError("Invalid build run ID")
    path = f"/repos/{FORK}/actions/runs/{run_id}"
    run = api.call(path)
    if (run["path"] != f".github/workflows/{WORKFLOW}" or run["status"] != "completed"
            or (run["head_repository"] or {}).get("full_name") != FORK or run["head_branch"] != branch):
        raise ValueError("A publication retry needs a completed Freesm build from this repository and branch")
    jobs = api.pages(f"{path}/jobs", key="jobs")
    if not any(job["name"] == "build" and job["conclusion"] == "success" for job in jobs):
        raise ValueError("The selected run has no successful build job")
    artifacts = [artifact for artifact in api.pages(f"{path}/artifacts", key="artifacts", name="freesm-verified")
                 if artifact["name"] == "freesm-verified" and not artifact["expired"]]
    if len(artifacts) != 1:
        raise ValueError("The selected run must have one unexpired freesm-verified artifact")
    revision = run["head_sha"]
    if not SHA.fullmatch(revision):
        raise ValueError("Invalid fork build revision SHA")
    subprocess.run(["git", "merge-base", "--is-ancestor", revision, "HEAD"], cwd=ROOT, check=True)
    changed = subprocess.check_output(
        ["git", "diff", "--name-only", revision, "HEAD", "--", "patches", "policy", "scripts",
         ":(exclude)policy/manual-release.json", ":(exclude)scripts/release.py", ":(exclude)scripts/publish.py"],
        cwd=ROOT, text=True,
    )
    if changed:
        raise ValueError(f"Build inputs changed since run {run_id}:\n{changed.rstrip()}")
    return revision


def attempted(api, identity, before=None, active_only=False):
    prefix = f"Freesm {identity} "
    for run in api.pages(f"/repos/{FORK}/actions/workflows/{WORKFLOW}/runs", key="workflow_runs"):
        if before is not None and run["run_number"] >= before:
            continue
        if run["display_title"].startswith(prefix):
            if not active_only or run["status"] != "completed":
                return True
    return False


def issues(api):
    return (item for item in api.pages(f"/repos/{FORK}/issues", state="all") if "pull_request" not in item)


def check(api, branch):
    candidate = upstream_release(api)
    previous = previous_release(api)
    state = decision(candidate, previous)
    if state != "new":
        print(f"Upstream {candidate.tag} is {state}.")
        return
    if attempted(api, candidate.identity) or any(f"<!-- freesm-blocked:{candidate.identity}:" in (item["body"] or "") for item in issues(api)):
        print(f"Upstream {candidate.tag} already has an attempt. Use a manual retry after resolving any failure.")
        return
    api.call(f"/repos/{FORK}/actions/workflows/{WORKFLOW}/dispatches", data={
        "ref": branch,
        "inputs": {"mode": "auto", "tag": candidate.tag, "release_id": str(candidate.id), "commit": candidate.commit},
    })
    print(f"Dispatched {candidate.tag} ({candidate.identity}).")


def output(**values):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
        for key, value in values.items():
            file.write(f"{key}={value}\n")


def plan(api, args):
    candidate = upstream_release(api, args.tag if args.mode == "rebuild" else None)
    previous = previous_release(api)
    state = decision(candidate, previous)
    if args.tag and args.tag != candidate.tag:
        print(f"{args.tag} is superseded by {candidate.tag}.")
        return
    if args.mode == "auto":
        if str(candidate.id) != args.release_id or candidate.commit != args.commit:
            raise ValueError("The dispatched upstream release no longer matches the official tag")
        if state != "new" or attempted(api, candidate.identity, before=args.run_number):
            print("Automatic attempt already recorded.")
            return
    if args.mode == "retry" and state != "new":
        raise ValueError("A retry requires an unpublished current stable release")
    revision = os.environ["GITHUB_SHA"]
    if args.reuse_build_run_id:
        if args.mode != "refresh":
            raise ValueError("Reuse of a verified build requires refresh mode")
        revision = reusable_build(api, args.reuse_build_run_id, os.environ["GITHUB_REF_NAME"])
    if args.mode == "refresh":
        tag = publication_tag(candidate, previous, args.mode, revision)
        existing = api.call(f"/repos/{FORK}/releases/tags/{quote(tag, safe='')}", missing=True)
        if existing is not None and not existing["draft"]:
            print(f"Fork revision {tag} is already published.")
            return
    api_commit = api.call(f"/repos/{UPSTREAM}/git/commits/{candidate.commit}")
    if not api_commit["verification"]["verified"]:
        raise ValueError("The tagged upstream commit does not have a verified signature")
    output(build=str(not args.reuse_build_run_id).lower(), publish=str(args.mode != "rebuild").lower(),
           reuse_build_run_id=args.reuse_build_run_id, fork_revision=revision, tag=candidate.tag, release_id=candidate.id,
           commit=candidate.commit, tag_object=candidate.tag_object,
           previous=previous.commit if previous else BASELINE["commit"],
           published_at=candidate.published_at, upstream_size=candidate.official_image_bytes)


def report(api, args):
    if not TAG.fullmatch(args.tag) or not re.fullmatch(r"[1-9][0-9]*:[0-9a-f]{40}", args.identity):
        raise ValueError("Cannot report a failure without a validated upstream identity")
    if args.kind not in {"source", "audit", "build", "package", "publish"}:
        raise ValueError("Unknown blocking stage")
    findings = json.loads(args.findings.read_text()) if args.findings and args.findings.is_file() else []
    keys = sorted({(item["path"], item["rule"]) for item in findings})
    fingerprint = hashlib.sha256(json.dumps(keys).encode()).hexdigest()[:12]
    marker = BLOCK.format(identity=args.identity, kind=args.kind, fingerprint=fingerprint)
    if any(marker in (item["body"] or "") for item in issues(api)):
        print("This failure has already been reported.")
        return
    release_id, commit = args.identity.split(":")
    run = quote(str(args.run_id), safe="")
    body = (
        f"{marker}\n"
        f"Upstream [Freesm {args.tag}](https://github.com/{UPSTREAM}/releases/tag/{args.tag}) "
        f"has release ID `{release_id}` and commit `{commit}`.\n\n"
        f"The `{args.kind}` gate failed. See [the run and its test output](https://github.com/{FORK}/actions/runs/{run}). "
        "The preceding verified release is still available.\n"
    )
    for finding in findings[:30]:
        path, line, rule = finding["path"], finding["line"], finding["rule"]
        if re.fullmatch(r"[A-Za-z0-9_./+ -]+", path) and type(line) is int and re.fullmatch(r"[a-z-]+", rule):
            body += f"\n- `{path}:{line}` needs review for `{rule}`."
    body += (
        "\n\nReview the upstream diff and the failed gate, then dispatch the build workflow in "
        "`retry` mode from the default branch.\n"
    )
    api.call(f"/repos/{FORK}/issues", data={"title": f"Freesm {args.tag} blocked at the {args.kind} gate", "body": body})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check_cmd = commands.add_parser("check")
    check_cmd.add_argument("branch")
    plan_cmd = commands.add_parser("plan")
    plan_cmd.add_argument("--mode", choices=["auto", "retry", "rebuild", "refresh"], required=True)
    plan_cmd.add_argument("--tag", default="")
    plan_cmd.add_argument("--release-id", default="")
    plan_cmd.add_argument("--commit", default="")
    plan_cmd.add_argument("--reuse-build-run-id", default="")
    plan_cmd.add_argument("--run-number", type=int, required=True)
    report_cmd = commands.add_parser("report")
    report_cmd.add_argument("tag")
    report_cmd.add_argument("identity")
    report_cmd.add_argument("kind")
    report_cmd.add_argument("run_id", type=int)
    report_cmd.add_argument("--findings", type=Path)
    commands.add_parser("check-source")
    args = parser.parse_args()
    api = GitHub(os.environ.get("GH_TOKEN", ""))
    if args.command == "check":
        check(api, args.branch)
    elif args.command == "plan":
        plan(api, args)
    elif args.command == "report":
        report(api, args)
    else:
        print(json.dumps(asdict(upstream_release(api)), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
