import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import release


OLD = "26.05.6-nebius-1+build2"
NEW = "26.05.7-nebius-1"
NOBLE = "ubuntu24.04"
NEXT = "ubuntu26.04"


def target(version, revision, *distributions):
    image = "cr.nebius.cloud/ml-containers/slurm:" + version.replace("+", "-")
    return dict(slurm_version=version, deb_release=revision, distributions=[
        dict(name=d, image=f"{image}-doca3.5-{d}-20261217145640") for d in distributions
    ])


def rows(*entries):
    return release.targets({"targets": entries})


def published(bundle, entries, distro=NOBLE, legacy=False):
    tag = f"{release.PACKAGE}-{bundle}"
    names = release.filenames(entries, distro)
    if not legacy:
        tag += "-" + distro
    return dict(tag_name=tag, draft=False, assets=[dict(name=n) for n in names])


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.rows = rows(target(OLD, 9, NOBLE, NEXT))
        self.history = release.history([published(9, self.rows)])

    def test_first_revision_and_independent_bundle(self):
        first = rows(target(NEW, 1, NOBLE, NEXT))
        self.assertEqual(release.plan(10, first, self.history, "sha"), first)
        for bundle in (9, 11):
            with self.assertRaisesRegex(ValueError, "bundle_release 10"):
                release.plan(bundle, first, self.history, "sha")
        with self.assertRaisesRegex(ValueError, "deb_release 1,"):
            release.plan(10, rows(target(NEW, 10, NOBLE)), self.history, "sha")

    def test_mixed_revisions_and_backport(self):
        later = rows(target(NEW, 1, NOBLE))
        self.history.update(release.history([published(10, later)]))
        changes = rows(target(NEW, 2, NOBLE), target(OLD, 10, NOBLE))
        self.assertEqual(release.plan(11, changes, self.history, "sha"), changes)
        self.assertEqual(changes[1]["package_version"], OLD + "-10")

    def test_new_distribution_uses_next_slurm_revision(self):
        both = rows(target(OLD, 10, NOBLE, NEXT))
        self.assertEqual(release.plan(10, both, self.history, "sha"), both)
        with self.assertRaisesRegex(ValueError, "ubuntu26.04 has no package"):
            release.plan(10, self.rows, self.history, "sha")

    def test_revision_cannot_reset_or_skip(self):
        for revision in (1, 11):
            with self.subTest(revision=revision), self.assertRaisesRegex(ValueError, "deb_release 10"):
                release.plan(10, rows(target(OLD, revision, NOBLE)), self.history, "sha")

    def test_legacy_release_without_distribution_suffix(self):
        history = release.history([published(9, self.rows, legacy=True)])
        rebuild = rows(target(OLD, 10, NOBLE))
        self.assertEqual(release.plan(10, rebuild, history, "sha"), rebuild)
        self.assertEqual(release.build_targets(self.rows[:1], history), [])

    def test_unchanged_revision_skips_even_if_image_changed(self):
        old = target(OLD, 9, NOBLE)
        old["distributions"][0]["image"] += "@sha256:" + "a" * 64
        bundle = rows(old, target(NEW, 1, NOBLE))
        self.assertEqual(release.plan(10, bundle, self.history, "sha"), bundle[1:])
        with self.assertRaisesRegex(ValueError, "No packages selected"):
            release.plan(10, bundle[:1], self.history, "sha")

    def test_one_bump_builds_every_distribution_at_the_same_revision(self):
        self.history.update(release.history([published(9, self.rows, NEXT)]))
        entry = target(OLD, 10, NOBLE, NEXT)
        entry["distributions"][1]["image"] += "@sha256:" + "a" * 64
        selected = release.plan(10, rows(entry), self.history, "sha")
        self.assertEqual([row["distribution"] for row in selected], [NOBLE, NEXT])
        self.assertEqual({row["package_version"] for row in selected}, {OLD + "-10"})

    def test_per_distribution_revision_is_rejected(self):
        entry = target(OLD, 10, NOBLE, NEXT)
        entry["distributions"][0]["deb_release"] = 9
        with self.assertRaisesRegex(ValueError, "only on the Slurm version"):
            rows(entry)
        del entry["deb_release"]
        with self.assertRaisesRegex(ValueError, "positive integer"):
            rows(entry)

    def test_skip_all_distributions_of_an_unbumped_version(self):
        self.history.update(release.history([published(9, self.rows, NEXT)]))
        supported = rows(target(OLD, 9, NOBLE, NEXT), target(NEW, 1, NEXT))
        self.assertEqual(release.plan(10, supported, self.history, "sha"), supported[2:])

    def test_two_updates_and_one_unchanged_version(self):
        third = "26.05.8"
        self.history.update(release.history([
            published(11, rows(target(NEW, 1, NOBLE))),
            published(12, rows(target(third, 1, NOBLE))),
        ]))
        supported = rows(target(OLD, 10, NOBLE), target(NEW, 2, NOBLE), target(third, 1, NOBLE))
        self.assertEqual(release.plan(13, supported, self.history, "sha"), supported[:2])

    def test_duplicate_invalid_and_empty_targets(self):
        valid = target(OLD, 9, NOBLE)
        for entries in [[], [valid, valid], [target(OLD, 9, NOBLE, NOBLE)],
                        [target(OLD, 0, NOBLE)], [target(OLD, True, NOBLE)],
                        [target(OLD, 9)], [dict(valid, slurm_version=NEW)]]:
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                rows(*entries)

    @patch("release.run")
    def test_tag_commit_handles_lightweight_annotated_and_missing_tags(self, run):
        run.return_value = "abc\trefs/tags/test"
        self.assertEqual(release.tag_commit("test"), "abc")
        run.return_value += "\ndef\trefs/tags/test^{}"
        self.assertEqual(release.tag_commit("test"), "def")
        run.return_value = ""
        self.assertIsNone(release.tag_commit("test"))

    @patch("release.tag_commit", return_value="same")
    def test_partial_retry_checks_source_and_skips_published_distribution(self, tag_commit):
        both = rows(target(NEW, 1, NOBLE, NEXT))
        self.history.update(release.history([published(10, both)]))
        self.assertEqual(release.plan(10, both, self.history, "same", retry=True), both[1:])
        tag_commit.assert_called_once_with(f"{release.PACKAGE}-10-{NOBLE}")
        with self.assertRaisesRegex(ValueError, "already published"):
            release.plan(10, both[:1], self.history, "same", retry=True)
        for commit in ("different", None):
            tag_commit.return_value = commit
            with self.subTest(commit=commit), self.assertRaisesRegex(ValueError, "current commit"):
                release.plan(10, both, self.history, "same", retry=True)

    def test_partial_retry_rejects_missing_or_unexpected_assets(self):
        both = rows(target(NEW, 1, NOBLE, NEXT))
        record = published(10, both)
        for assets in (record["assets"][:-1], record["assets"] + [{"name": "extra.so"}]):
            history = release.history([dict(record, assets=assets)])
            with self.assertRaisesRegex(ValueError, "missing or unexpected assets"):
                release.plan(10, both, history, "same", retry=True)

    @patch("release.tag_commit", return_value="same")
    def test_retry_matches_only_selected_assets(self, tag_commit):
        supported = rows(target(OLD, 9, NOBLE), target(NEW, 1, NOBLE, NEXT))
        self.history.update(release.history([published(10, supported[1:])]))
        pending = release.plan(10, supported, self.history, "same", retry=True)
        self.assertEqual(pending, supported[2:])

    def test_verify_blocks_draft_for_same_tag_only(self):
        draft = dict(published(9, self.rows), draft=True)
        with self.assertRaisesRegex(ValueError, "existing draft"):
            release.history([draft], draft["tag_name"])
        self.assertEqual(release.history([draft], f"{release.PACKAGE}-9-{NEXT}"), {})

    def test_complete_distribution_assets(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / "artifacts"
            directory.mkdir()
            files = release.filenames(self.rows, NOBLE)
            self.assertEqual(len(files), 4)
            self.assertIn(f"spank-nccl-inspector-preconf_{OLD}-9_amd64.deb", files)
            self.assertIn(f"spank_nccl_inspector_preconf_{OLD}-9_arm64.so", files)
            with self.assertRaisesRegex(ValueError, "Missing"):
                release.verify(self.rows, NOBLE, directory)
            for name in files:
                (directory / name).write_text("asset")
            release.verify(self.rows, NOBLE, directory)
            self.assertEqual({f.name for f in directory.iterdir()}, files)
            self.assertIn(OLD + "-9", (Path(tmp) / "release_body.md").read_text())
            (directory / "extra.so").write_text("unexpected")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                release.verify(self.rows, NOBLE, directory)

    def test_pr_can_list_drop_or_restore_published_pairs_without_bumping_bundle(self):
        pages = json.dumps([[published(9, self.rows), published(9, self.rows, NEXT)]])
        for distros in [(NOBLE, NEXT), (NOBLE,), (NOBLE, NEXT)]:
            config = json.dumps(dict(bundle_release=9, targets=[target(OLD, 9, *distros)]))
            with patch.object(sys, "argv", ["release.py", "--check"]):
                with patch("release.run", side_effect=[config, "sha", pages]):
                    release.main()

    def test_bumped_revision_requires_bundle_increment(self):
        with self.assertRaisesRegex(ValueError, "bundle_release 10"):
            release.plan(9, rows(target(OLD, 10, NOBLE)), self.history, "sha")

    def test_dispatch_outputs_only_selected_distributions(self):
        config = json.dumps(dict(bundle_release=10, targets=[
            target(OLD, 9, NOBLE), target(NEW, 1, NOBLE, NEXT)
        ]))
        pages = json.dumps([[], [published(9, self.rows)]])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "output"
            with patch.dict(os.environ, GITHUB_OUTPUT=str(path)), patch.object(sys, "argv", ["release.py"]):
                with patch("release.run", side_effect=[config, "sha", pages]):
                    release.main()
            outputs = dict(line.split("=", 1) for line in path.read_text().splitlines())
            self.assertEqual(outputs["bundle"], "10")
            self.assertEqual(json.loads(outputs["distributions"]), [NOBLE, NEXT])
            self.assertEqual(json.loads(outputs["targets"]), rows(target(NEW, 1, NOBLE, NEXT)))
