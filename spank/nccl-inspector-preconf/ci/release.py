"""Plan and verify NCCL Inspector releases. Only the workflow publishes assets."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "spank-nccl-inspector-preconf"
ARCHES = ("amd64", "arm64")
TAG = re.compile(rf"{PACKAGE}-(\d+)(?:-(ubuntu\d+\.\d+))?")
DEB = re.compile(rf"{PACKAGE}_(.+)-(\d+)_(?:amd64|arm64)\.deb")


class Published(NamedTuple):
    tag: str
    assets: set
    revisions: dict


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def positive(value, key):
    if type(value) is not int or value < 1:
        raise ValueError(f"{key} must be a positive integer")
    return value


def targets(config):
    """Flatten the per-version config to one matrix row per Slurm/Ubuntu pair."""
    rows = []
    seen = set()
    for target in config["targets"]:
        version = target["slurm_version"]
        if not re.fullmatch(r"[0-9][0-9A-Za-z.+~-]*", version):
            raise ValueError(f"Invalid Slurm version {version}")
        if version in seen:
            raise ValueError(f"Duplicate Slurm version {version}")
        seen.add(version)
        revision = positive(target.get("deb_release"), f"{version} deb_release")
        distributions = set()
        for distro in target["distributions"]:
            name, image = distro["name"], distro["image"]
            if "deb_release" in distro:
                raise ValueError(f"{version}/{name}: set deb_release only on the Slurm version")
            if name in distributions or not re.fullmatch(r"ubuntu\d+\.\d+", name):
                raise ValueError(f"{version}: duplicate or invalid distribution {name}")
            distributions.add(name)
            prefix = "cr.nebius.cloud/ml-containers/slurm:" + version.replace("+", "-")
            pattern = (re.escape(prefix) + r"(?:-doca[\d.]+)?-" + re.escape(name)
                       + r"-\d{14}(?:@sha256:[a-f0-9]{64})?")
            if not re.fullmatch(pattern, image):
                raise ValueError(f"{version}/{name}: check the pinned Slurm image {image}")
            rows.append({
                "slurm_version": version,
                "deb_release": revision,
                "package_version": f"{version}-{revision}",
                "distribution": name,
                "image": image,
            })
        if not distributions:
            raise ValueError(f"{version}: no distributions")
    if not rows:
        raise ValueError("Specify at least one release target")
    return rows


def history(releases, publishing_tag=None):
    """Read both legacy unsuffixed tags and distribution-specific releases."""
    result = {}
    for release in releases:
        match = TAG.fullmatch(release["tag_name"])
        if release["draft"] and release["tag_name"] == publishing_tag:
            # The release action would reuse the draft, including any stale assets.
            raise ValueError(f"Resolve the existing draft for {publishing_tag} before publishing")
        if not match or release["draft"]:
            continue
        bundle, distro = match.groups()
        assets = {asset["name"] for asset in release["assets"]}
        packages = {}
        for name in assets:
            if name.endswith(".deb"):
                deb = DEB.fullmatch(name)
                if not deb:
                    raise ValueError(f"Unrecognized package {name}")
                version, revision = deb.groups()
                packages[version] = max(int(revision), packages.get(version, 0))
        if not packages:
            raise ValueError(f"No Debian packages in {release['tag_name']}")
        result[int(bundle), distro] = Published(release["tag_name"], assets, packages)
    return result


def filenames(rows, distro):
    names = set()
    for row in rows:
        if row["distribution"] != distro:
            continue
        for arch in ARCHES:
            suffix = f"_{row['package_version']}_{arch}"
            names.add(PACKAGE + suffix + ".deb")
            names.add(PACKAGE.replace("-", "_") + suffix + ".so")
    return names


def tag_commit(tag):
    ref = f"refs/tags/{tag}"
    # Annotated tags have a separate peeled ref pointing to the commit.
    peeled = ref + "^{}"
    output = run("git", "ls-remote", "--tags", "origin", ref, peeled)
    refs = {name: sha for sha, name in (line.split() for line in output.splitlines())}
    return refs.get(peeled, refs.get(ref))


def build_targets(rows, published):
    """A Slurm revision bump selects every listed distribution for that version."""
    latest = {}
    available = set()
    for (_, distro), record in published.items():
        for version, revision in record.revisions.items():
            latest[version] = max(latest.get(version, 0), revision)
            # Before distribution-specific tags, releases targeted Ubuntu 24.04.
            available.add((version, distro or "ubuntu24.04", revision))

    selected = []
    for row in rows:
        version, distro = row["slurm_version"], row["distribution"]
        revision = row["deb_release"]
        previous = latest.get(version, 0)
        if revision == previous:
            if (version, distro, revision) not in available:
                raise ValueError(f"{version}/{distro} has no package at revision {revision}. "
                                 f"Set deb_release {previous + 1} for {version}")
        elif revision == previous + 1:
            selected.append(row)
        else:
            raise ValueError(f"{version}: expected deb_release {previous + 1}, got {revision}")
    return selected


def plan(bundle, rows, published, sha, retry=False):
    latest = max((number for number, _ in published), default=0)
    current = {d: record for (n, d), record in published.items() if n == bundle}
    if bundle == latest and not retry and not build_targets(rows, published):
        # A PR may update the support list without requesting a release.
        return []
    if bundle != latest + 1 and not (retry and current and bundle == latest):
        raise ValueError(f"Expected bundle_release {latest + 1}, got {bundle}")

    # Reconstruct the original plan even when one distribution already shipped.
    earlier = {key: record for key, record in published.items() if key[0] < bundle}
    selected = build_targets(rows, earlier)
    if not selected:
        raise ValueError("No packages selected. Set the next deb_release on at least one Slurm version")
    for distro, record in current.items():
        if record.assets != filenames(selected, distro):
            raise ValueError(f"{record.tag} has missing or unexpected assets")
        if tag_commit(record.tag) != sha:
            raise ValueError(f"{record.tag} does not point to the current commit")
    pending = [row for row in selected if row["distribution"] not in current]
    if not pending:
        raise ValueError(f"Bundle {bundle} is already published")

    return pending


def verify(rows, distro, directory):
    expected = filenames(rows, distro)
    actual = set()
    for file in directory.iterdir():
        if not file.is_file() or not file.stat().st_size:
            raise ValueError(f"Invalid or empty artifact: {file}")
        actual.add(file.name)
    if not expected or expected != actual:
        raise ValueError(f"Missing or unexpected build artifacts: {sorted(expected ^ actual)}")
    notes = ["| Slurm version | Revision | Package version | Ubuntu | Architectures |",
             "| --- | --- | --- | --- | --- |"]
    for row in rows:
        if row["distribution"] != distro:
            continue
        notes.append(f"| `{row['slurm_version']}` | {row['deb_release']} | "
                     f"`{row['package_version']}` | {distro} | {', '.join(ARCHES)} |")
    (directory.parent / "release_body.md").write_text("\n".join(notes) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Validate the proposed revisions without publishing")
    mode.add_argument("--verify", help="Distribution to verify before publication")
    args = parser.parse_args()

    config = json.loads(run("yq", "-o=json", ".", "release.yaml"))
    bundle = positive(config["bundle_release"], "bundle_release")
    rows = targets(config)
    sha = run("git", "rev-parse", "HEAD")

    pages = json.loads(run("gh", "api", "--paginate", "--slurp",
                           "repos/{owner}/{repo}/releases?per_page=100"))
    publishing_tag = f"{PACKAGE}-{bundle}-{args.verify}" if args.verify else None
    published = history((release for page in pages for release in page), publishing_tag)

    pending = plan(bundle, rows, published, sha, retry=not args.check)
    if not pending:
        print("All configured revisions are already published.")
        return
    distributions = sorted({row["distribution"] for row in pending})
    if args.verify:
        if args.verify not in distributions:
            raise ValueError(f"{args.verify} is not pending publication")
        if tag_commit(publishing_tag) not in (None, sha):
            raise ValueError(f"{publishing_tag} already points to a different commit")
        verify(pending, args.verify, Path("artifacts"))
        return
    for row in pending:
        print(f"Bundle {bundle}: {row['package_version']} / {row['distribution']}")
    if not args.check and "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print(f"bundle={bundle}", file=output)
            print(f"targets={json.dumps(pending)}", file=output)
            print(f"distributions={json.dumps(distributions)}", file=output)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Release validation failed: {error}")
