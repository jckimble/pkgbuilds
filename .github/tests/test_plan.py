import importlib.util
import pathlib
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("plan", pathlib.Path(__file__).parents[1] / "scripts" / "plan.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class PlanTests(unittest.TestCase):
    def setUp(self):
        self.official = {"pacman": "7.1-1", "xorg-server": "21.1-1", "python": "3.14.1-1", "libpipewire": "1:1.6.12-1"}
        self.sources = {"google-chrome": "a", "xrdp": "b", "xorgxrdp": "c", "xorgxrdp-glamor": "h", "yay": "d", "pacrepo-cli": "e", "jckimble-keyring": "f", "pipewire-module-xrdp": "g"}
        self.previous = module.plan(self.official, {}, set(), self.sources, "key", "helper")
        self.assets = set()
        for name, entry in self.previous["packages"].items():
            filename = name + "-1-1-x86_64.pkg.tar.zst"
            entry["assets"] = [filename, filename + ".sig"]
            self.assets.update(entry["assets"])

    def plan(self, **changes):
        args = dict(official=self.official, previous=self.previous, available=self.assets, sources=self.sources,
                    fingerprint="key", helper="helper")
        args.update(changes)
        return module.plan(**args)

    def test_uncloned_gitlink(self):
        tree = "160000 commit abc\tgoogle-chrome\0" + "100644 blob def\tREADME.md\0"
        with patch.object(module.subprocess, "check_output", return_value=tree):
            self.assertEqual(module.package_sources(), {"google-chrome":"abc"})

    def test_unchanged(self):
        self.assertEqual(self.plan()["build"], [])

    def test_promoted_and_removed(self):
        official = dict(self.official, **{"google-chrome": "2-1"})
        sources = {k:v for k,v in self.sources.items() if k != "yay"}
        result = self.plan(official=official, sources=sources)
        self.assertEqual(result["build"], [])
        self.assertEqual(result["official"], ["google-chrome"])
        self.assertEqual(result["removed"], ["google-chrome", "yay"])

    def test_xorg_update(self):
        result = self.plan(official=dict(self.official, **{"xorg-server": "21.2-1"}))
        self.assertEqual(result["build"], ["xorgxrdp", "xorgxrdp-glamor"])

    def test_pipewire_update(self):
        result = self.plan(official=dict(self.official, libpipewire="1:1.6.13-1"))
        self.assertEqual(result["build"], ["pipewire-module-xrdp"])

    def test_xrdp_update(self):
        result = self.plan(sources=dict(self.sources, xrdp="new"))
        self.assertEqual(result["build"], ["xorgxrdp", "xorgxrdp-glamor", "xrdp"])

    def test_python_and_pacman_abi(self):
        result = self.plan(official=dict(self.official, python="3.15.0-1", pacman="7.2-1"))
        self.assertEqual(result["build"], ["pacrepo-cli", "yay"])

    def test_missing_signature(self):
        self.assets.remove("google-chrome-1-1-x86_64.pkg.tar.zst.sig")
        self.assertEqual(self.plan()["build"], ["google-chrome"])

    def test_key_change(self):
        self.assertEqual(self.plan(fingerprint="new")["build"], sorted(self.sources))

    def test_test_keyring(self):
        self.assertEqual(self.plan(test=True)["build"], ["jckimble-keyring"])

    def test_stale_file(self):
        stale = "kr-bin-1-1-x86_64.pkg.tar.zst"
        self.assets.add(stale)
        self.assertEqual(self.plan()["stale"], [stale])

if __name__ == "__main__":
    unittest.main()
