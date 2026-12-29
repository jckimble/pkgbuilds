import importlib.util
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("publish", pathlib.Path(__file__).parents[1] / "scripts" / "publish.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class PublishTests(unittest.TestCase):
    def exercise(self, fail=False):
        with tempfile.TemporaryDirectory() as d:
            base = pathlib.Path(d)
            stage = base / "stage"
            stage.mkdir()
            package = "new-1-1-x86_64.012345.pkg.tar.zst"
            obsolete = "old-1-1-x86_64.pkg.tar.zst"
            fixed = ["test.db.tar.gz", "test.db.tar.gz.sig", "test.files.tar.gz", "test.files.tar.gz.sig",
                     "test.db.sig", "test.db", "test.files.sig", "test.files", "public.gpg", "build-manifest.json"]
            manifest = {"packages":{"new":{"assets":[package,package+".sig"]}},"retained":[]}
            for name in fixed + [package,package+".sig"]:
                (stage / name).write_text(json.dumps(manifest) if name == "build-manifest.json" else "new")
            live = {name: "old" for name in fixed + [obsolete,obsolete+".sig"]}
            operations = []
            def release():
                return {"assets":[{"name":name} for name in live]}
            def command(*args, **kwargs):
                operations.append(args)
                if args[0] == "docker":
                    if fail:
                        raise RuntimeError("simulated live smoke failure")
                    return
                action = args[2]
                if action == "download":
                    name = args[args.index("-p")+1]
                    target = pathlib.Path(args[args.index("-D")+1]) / name
                    target.write_text(live[name])
                elif action == "upload":
                    path = pathlib.Path(args[4])
                    live[path.name] = path.read_text()
                elif action == "delete-asset":
                    del live[args[4]]
                else:
                    raise AssertionError(args)
            oldcwd = pathlib.Path.cwd()
            try:
                os.chdir(base)
                with patch.object(module, "release", release), patch.object(module, "cmd", command), \
                     patch.object(module.subprocess, "check_output", return_value="head\n"), \
                     patch.dict(os.environ, {"GITHUB_REPOSITORY":"test/repo"}), \
                     patch("sys.argv", ["publish.py","--repo","test","--head","head"]):
                    if fail:
                        with self.assertRaisesRegex(RuntimeError,"simulated live smoke failure"):
                            module.main()
                    else:
                        module.main()
            finally:
                os.chdir(oldcwd)
            if fail:
                for name in fixed:
                    self.assertEqual(live[name], "old")
                self.assertIn(obsolete, live)
                self.assertFalse(any(a[0]=="gh" and a[2]=="delete-asset" for a in operations))
            else:
                self.assertNotIn(obsolete, live)
                self.assertIn(package, live)
                first_upload = next(a for a in operations if a[0]=="gh" and a[2]=="upload")
                self.assertIn(package, first_upload[4])
                smoke = next(i for i,a in enumerate(operations) if a[0]=="docker")
                cleanup = next(i for i,a in enumerate(operations) if a[0]=="gh" and a[2]=="delete-asset")
                self.assertGreater(cleanup, smoke)
    def test_publish_order(self):
        self.exercise()
    def test_rollback_no_cleanup(self):
        self.exercise(fail=True)

if __name__ == "__main__":
    unittest.main()
