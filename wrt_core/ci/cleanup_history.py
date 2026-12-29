#!/usr/bin/env python3
"""Retain the two latest firmware releases per configuration and ten completed builds."""
from collections import defaultdict
from datetime import datetime
import hashlib
import json
import os
import re
import time

from firmware_outputs import select_models
from firmware_release import github, require


WORKFLOWS = {".github/workflows/" + name + ".yml" for name in
             ("build_wrt", "release_wrt", "release_wrt_all")}
TAG = re.compile(
    r"(?P<model>[a-z0-9_]+_(?:immwrt|libwrt))_"
    r"(?:(?P<legacy>[0-9]{2}\.[0-9]{2}\.[0-9]{2}_[0-9]{2}\.[0-9]{2}\.[0-9]{2})"
    r"|k[0-9]+\.[0-9]+\.[0-9]+_(?P<day>[0-9]{8})_r(?P<run>[1-9][0-9]*)"
    r"\.[1-9][0-9]*_(?P<sha>[a-f0-9]{12}))"
)


def pages(api, path, field=None):
    rows = []
    page = 1
    while True:
        result = api("GET", f"{path}?per_page=100&page={page}")
        batch = result[field] if field else result
        require(isinstance(batch, list), f"Invalid response for {path}")
        rows.extend(batch)
        if len(batch) < 100:
            return rows
        page += 1


def unique(rows, key):
    indexed = {row[key]: row for row in rows}
    require(len(indexed) == len(rows), f"Duplicate {key} in snapshot")
    return indexed


def tag_plan(refs, releases):
    """Return eligible lightweight tags and their observed commit IDs."""
    models = set(select_models("all"))
    records = unique(releases, "tag_name")
    unique(releases, "id")
    versions, orphans = defaultdict(list), defaultdict(list)
    for name, ref in unique(refs, "ref").items():
        tag = name.removeprefix("refs/tags/")
        match = TAG.fullmatch(tag)
        obj = ref["object"]
        if not name.startswith("refs/tags/") or not match or match["model"] not in models:
            continue
        if obj["type"] != "commit" or not re.fullmatch("[a-f0-9]{40}", obj["sha"]):
            continue
        if match["sha"] and not obj["sha"].startswith(match["sha"]):
            continue
        try:
            day = (datetime.strptime("20" + match["legacy"], "%Y.%m.%d_%H.%M.%S")
                   if match["legacy"] else datetime.strptime(match["day"], "%Y%m%d")).date()
        except ValueError:
            continue
        model = match["model"]
        if tag not in records:
            orphans[model].append((day, tag, obj["sha"]))
            continue
        row = records[tag]
        if (row["draft"] is not False or row["prerelease"] is not False or not row["published_at"]
                or (re.fullmatch("[a-f0-9]{40}", row.get("target_commitish", "")) and
                    row["target_commitish"] != obj["sha"])
                or row["author"]["login"] != "github-actions[bot]" or not row["assets"]
                or any(a["state"] != "uploaded" for a in row["assets"])):
            continue
        published = datetime.strptime(row["published_at"], "%Y-%m-%dT%H:%M:%SZ")
        versions[model].append((published, row["id"], day, tag, obj["sha"]))

    planned = {}
    for model, items in versions.items():
        if len(items) < 2:
            continue
        items.sort(reverse=True)
        for _, _, _, tag, sha in items[2:]:
            if records[tag].get("immutable") is False:
                planned[tag] = sha
        # A new tag can exist before its draft. Require two newer build dates.
        cutoff = min(items[0][2], items[1][2])
        for day, tag, sha in orphans[model]:
            if day < cutoff:
                planned[tag] = sha
    return planned


def run_plan(runs, protected):
    completed = [r for r in unique(runs, "id").values() if r["path"] in WORKFLOWS
                 and r["event"] == "workflow_dispatch" and r["status"] == "completed"]
    completed.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
    return [r for r in completed[10:] if r["id"] not in protected]


def identity(record):
    return (record["id"], record["tag_name"], record["published_at"], record["draft"],
            record["prerelease"], record["immutable"], record["author"]["login"],
            record.get("updated_at"), sorted((a["id"], a["state"]) for a in record["assets"]))


def fingerprint(tags, releases):
    records = {r["tag_name"]: identity(r) for r in releases if r["tag_name"] in tags}
    return hashlib.sha256(json.dumps([tags, records], sort_keys=True).encode()).hexdigest()


def check_ref(api, tag, sha):
    ref = api("GET", "git/ref/tags/" + tag)
    require(ref["ref"] == "refs/tags/" + tag and ref["object"]["type"] == "commit"
            and ref["object"]["sha"] == sha, f"Changed tag {tag}")


def delete_tags(api, tags, releases, refs):
    records = unique(releases, "tag_name")
    current = releases
    for tag, sha in sorted(tags.items()):
        if current is not releases:
            require(tag_plan(refs, current).get(tag) == sha, f"Retention changed for {tag}")
        check_ref(api, tag, sha)
        if tag in records:
            row = records[tag]
            path = f"releases/{row['id']}"
            require(identity(api("GET", path)) == identity(row), f"Changed release {tag}")
            api("DELETE", path)
            print(f"Deleted release {tag} ({len(row['assets'])} assets)", flush=True)
            time.sleep(1)
        # The list includes drafts, unlike the public release-by-tag endpoint.
        current = pages(api, "releases")
        require(all(r["tag_name"] != tag for r in current), f"Tag still in use: {tag}")
        check_ref(api, tag, sha)
        api("DELETE", "git/refs/tags/" + tag)
        print(f"Deleted tag {tag} at {sha}", flush=True)
        time.sleep(1)


def delete_runs(api, runs):
    for run in runs:
        path = f"actions/runs/{run['id']}"
        current = api("GET", path)
        require(all(current[k] == run[k] for k in ("id", "path", "event", "status", "run_attempt", "created_at")),
                f"Changed run {path}")
        api("DELETE", path)
        print(f"Deleted {path}", flush=True)
        time.sleep(1)


def clean(api, mode, expected="", trigger=0):
    require(mode in {"preview", "tags", "runs", "all"}, "Unknown cleanup mode")
    releases = pages(api, "releases")
    tags, refs = {}, []
    if mode != "runs":
        refs = api("GET", "git/matching-refs/tags/")
        tags = tag_plan(refs, releases)
        digest = fingerprint(tags, releases)
        require(not expected or digest == expected, "Tag cleanup plan changed since preview")
        selected = [r for r in releases if r["tag_name"] in tags]
        assets = sum(len(r["assets"]) for r in selected)
        print(f"Tag plan SHA256 {digest}")
        print(f"Plan: {len(tags)} tags, {len(selected)} releases, {assets} assets")
        for tag in sorted(tags):
            print(f"  {tag} at {tags[tag]}")
    runs = []
    if mode != "tags":
        protected = {trigger}
        for row in releases:
            match = TAG.fullmatch(row["tag_name"] or "")
            if match and match["run"] and row["tag_name"] not in tags:
                protected.add(int(match["run"]))
        runs = run_plan(pages(api, "actions/runs", "workflow_runs"), protected)
        print(f"Plan: {len(runs)} completed firmware runs", [r["id"] for r in runs])
    if mode != "preview":
        if tags:
            delete_tags(api, tags, releases, refs)
        delete_runs(api, runs)
    print(f"{mode} complete", flush=True)


if __name__ == "__main__":
    require(os.environ["GITHUB_REF"] == "refs/heads/master", "Cleanup requires master")
    require(os.environ["GITHUB_REPOSITORY"] == "BlackHu-art/openwrt_release", "Unexpected repository")
    clean(github, os.environ.get("MODE", "preview"), os.environ.get("EXPECTED_PLAN", ""),
          int(os.environ.get("TRIGGER_RUN") or 0))
