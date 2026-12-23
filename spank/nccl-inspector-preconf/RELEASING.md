# Releasing the NCCL Inspector SPANK plugin

[release.yaml](release.yaml) lists all supported Slurm versions and Ubuntu
distributions. **Each Slurm version has one `deb_release`.** Bumping it builds
every listed Ubuntu distribution for both amd64 and arm64. All those packages
use the same Debian version, `<slurm_version>-<deb_release>`.

## Choose what to build

| Goal | What to put in `release.yaml` |
| --- | --- |
| Support a new Slurm version | Set `deb_release: 1` next to `slurm_version`. |
| Rebuild a Slurm version or add a new Ubuntu distribution | Set `deb_release` to the highest published revision for that Slurm version plus 1. |
| Keep supporting a version without rebuilding it | Keep its entry at the latest published revision. |
| Drop support | Remove the distribution or the whole Slurm entry. Existing packages remain available. |
| Restore support without rebuilding | Add the entry back if all listed distributions already have the latest revision for that Slurm version. |

Increase `bundle_release` by one when releasing any new packages. Leave it
unchanged for support list edits that require no builds.

Developers choose which Slurm versions need a rebuild. CI validates the
numbers against [GitHub releases](https://github.com/nebius/slurm-plugins/releases).
A source or image change alone does not trigger a build.

## Four releases in order

Suppose bundle 9 is the latest release and neither Slurm version below has
a package yet. Each cell shows the configured `deb_release` and the CI action.

| Bundle | What changed | Slurm `26.05.7` | Slurm `26.05.8` |
| --- | --- | --- | --- |
| **10** | Add `26.05.7` | **1** · Build | Not supported yet |
| **11** | Add `26.05.8` | **1** · Skip | **1** · Build |
| **12** | Update one Ubuntu image for `26.05.7` | **2** · Build | **1** · Skip |
| **13** | Ship a shared plugin fix | **3** · Build | **2** · Build |

### Bundle 12 · One Ubuntu image changes

Slurm `26.05.7` supports Ubuntu 24.04 and 26.04. Only the Ubuntu 26.04 image
changes. Bump `deb_release` from `1` to `2` once under `26.05.7`. Both
distributions get `26.05.7-2`. Leave `26.05.8` at revision `1` to skip it.

### Bundle 13 · Both Slurm versions need a fix

Bump `26.05.7` from revision `2` to `3` and `26.05.8` from `1` to `2`.
The resulting packages are `26.05.7-3` and `26.05.8-2`.

### What CI rejects

| Proposed change | Why it fails |
| --- | --- |
| Start Slurm `26.05.8` at revision `11` in bundle 11 | The first revision must be `1`. |
| Jump from revision `1` to `3` for `26.05.7` in bundle 12 | The next revision is `2`. |
| Set `deb_release` inside a distribution entry | The revision belongs to the Slurm version. |
| Request a new package without increasing the bundle number | A new bundle must use the next number. |
| Increase only the bundle number | At least one Slurm version must be selected. |

## Prepare and publish

1. List each Slurm version once in [release.yaml](release.yaml) with its
   `deb_release`. Under `distributions`, set `name` and `image` for each Ubuntu
   release. Check historical `.deb` filenames for the highest revision,
   including releases for distributions you no longer support.
2. Use the full timestamped image tag. Prefer pinning the multiarch index digest
   from `docker buildx imagetools inspect <image>`. Keep suffixes such as `+build2`
   in `slurm_version`. Only the image tag uses `-build2`.
3. Open a pull request and review the planned builds. Pull requests validate only.
4. After merging, run [Build NCCL Inspector Pre-Conf](https://github.com/nebius/slurm-plugins/actions/workflows/spank_nccl-inspector-preconf.yaml)
   manually on the merged commit.

Each selected Ubuntu distribution gets a GitHub release tagged
`spank-nccl-inspector-preconf-<bundle_release>-<distribution>` containing
`.deb` and `.so` files for the selected packages.

## Check locally

Run these commands from the plugin directory with Python 3, Mike Farah's
`yq` v4 and an authenticated GitHub CLI.

```sh
python3 -m unittest discover -s ci
python3 ci/release.py --check
```

## Retry a failed release

Before publishing a newer bundle, use **Re-run failed jobs** on the original
GitHub Actions run. Keep the same commit and revision numbers.

- If a build or download failed, retry the failed jobs. If the build artifacts
  have expired, rerun all jobs.
- If one Ubuntu release succeeded, CI skips it after checking the tag's commit
  and the expected asset names.
- If publication failed during upload, check GitHub Releases first. Resolve
  any leftover draft, conflicting tag or incomplete asset set before retrying.
  If all packages were published successfully, no retry is needed.
