"""Unit tests for berth's pure logic: leases, ports, .env merging.

Postgres and lsof are not exercised here; everything below runs against a
temporary BERTH_HOME and temporary repos.
"""

import importlib.util
import os
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "berth"


def load_berth():
    loader = SourceFileLoader("berth", str(SCRIPT))
    spec = importlib.util.spec_from_loader("berth", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


berth = load_berth()


class BerthHomeCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        os.environ["BERTH_HOME"] = str(self.home / "state")
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(os.environ.pop, "BERTH_HOME")

    def make_repo(self, name):
        repo = self.home / name
        repo.mkdir()
        return repo.resolve()


class TestDbName(BerthHomeCase):
    def test_deterministic_and_sanitized(self):
        repo = self.make_repo("My-Project.2")
        self.assertEqual(berth.db_name(repo), berth.db_name(repo))
        base = berth.db_name(repo).rsplit("_", 1)[0]
        self.assertEqual(base, "my_project_2")

    def test_different_paths_get_different_names(self):
        a = self.make_repo("app")
        b = self.home / "elsewhere" / "app"
        b.mkdir(parents=True)
        self.assertNotEqual(berth.db_name(a), berth.db_name(b.resolve()))


class TestAllocate(BerthHomeCase):
    def test_same_repo_reclaims_same_port(self):
        cfg = berth.load_config()
        repo = self.make_repo("app")
        first = berth.allocate(repo, cfg)
        berth.lease_path(first["port"]).unlink()
        second = berth.allocate(repo, cfg)
        self.assertEqual(first["port"], second["port"])

    def test_existing_lease_is_never_reused(self):
        cfg = berth.load_config()
        a = berth.allocate(self.make_repo("app-a"), cfg)
        b = berth.allocate(self.make_repo("app-b"), cfg)
        self.assertNotEqual(a["port"], b["port"])

    def test_hash_collision_probes_to_next_port(self):
        cfg = dict(berth.load_config(), port_range=[8100, 8101])
        a = berth.allocate(self.make_repo("app-a"), cfg)
        b = berth.allocate(self.make_repo("app-b"), cfg)
        self.assertEqual({a["port"], b["port"]}, {8100, 8101})

    def test_find_lease_by_repo_path(self):
        cfg = berth.load_config()
        repo = self.make_repo("app")
        lease = berth.allocate(repo, cfg)
        self.assertEqual(berth.find_lease(repo), lease)
        self.assertIsNone(berth.find_lease(self.make_repo("other")))


class TestMergeEnv(unittest.TestCase):
    def test_appends_to_empty(self):
        self.assertEqual(
            berth.merge_env("", {"PORT": "8100"}),
            "PORT=8100\n",
        )

    def test_updates_in_place_and_keeps_the_rest(self):
        before = "SECRET=abc\nPORT=9999\n# comment\n"
        after = berth.merge_env(before, {"PORT": "8100", "DATABASE_URL": "x"})
        self.assertEqual(after, "SECRET=abc\nPORT=8100\n# comment\nDATABASE_URL=x\n")

    def test_idempotent(self):
        updates = {"PORT": "8100", "DATABASE_URL": "x"}
        once = berth.merge_env("A=1\n", updates)
        self.assertEqual(once, berth.merge_env(once, updates))


class TestRepoActivity(BerthHomeCase):
    def test_fresh_file_counts_as_active(self):
        repo = self.make_repo("app")
        (repo / "notes.txt").write_text("hi")
        self.assertTrue(berth.repo_active_since(repo, cutoff=0))

    def test_old_repo_is_idle(self):
        repo = self.make_repo("app")
        (repo / "notes.txt").write_text("hi")
        future = os.stat(repo / "notes.txt").st_mtime + 3600
        self.assertFalse(berth.repo_active_since(repo, cutoff=future))


if __name__ == "__main__":
    unittest.main()
