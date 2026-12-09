import os
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / ".github/scripts/select-upstream.sh"

class ReleaseSelectionTests(unittest.TestCase):
    def invoke(self, latest, tags="", fail=False, major=2, floor="v2.0.11"):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            gh = root / "gh"
            gh.write_text("""#!/bin/sh
set -eu
[ "$FAKE_FAIL" = 0 ] || exit 23
case "$*" in
  *releases/latest*) printf '%s\\n' "$FAKE_LATEST";;
  *releases?*) printf '%s\\n' "$FAKE_TAGS";;
  *) exit 88;;
esac
""")
            gh.chmod(0o700)
            output, summary = root / "output", root / "summary"
            env = dict(os.environ, PATH=d+":"+os.environ["PATH"],
                       FAKE_LATEST=latest, FAKE_TAGS=tags, FAKE_FAIL=str(int(fail)),
                       GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(summary))
            r = subprocess.run(["bash",str(SCRIPT),"example/repo",str(major),floor],
                               env=env,capture_output=True,text=True,timeout=10)
            fields=dict(x.split("=",1) for x in output.read_text().splitlines()) if output.exists() else {}
            return r, fields, summary.read_text() if summary.exists() else ""

    def test_supported(self):
        r,o,s=self.invoke("v2.1.0")
        self.assertEqual(r.returncode,0)
        self.assertEqual((o["tag"],o["review_required"]),("v2.1.0","false"))

    def test_breaking_release(self):
        r,o,s=self.invoke("v4.0.1","v2.0.9\nv2.0.11\nv2.0.12-rc.1\nv4.0.1")
        self.assertEqual(r.returncode,0)
        self.assertEqual((o["tag"],o["review_required"]),("v2.0.11","true"))
        self.assertIn("Rolling publication is disabled",s)

    def test_python_legacy(self):
        r,o,_=self.invoke("v1.0.2","v0.7.0\nv0.7.1\nv1.0.2",major=0,floor="v0.7.1")
        self.assertEqual(r.returncode,0)
        self.assertEqual((o["version"],o["review_required"]),("0.7.1","true"))

    def test_no_compatible(self):
        r,o,_=self.invoke("v4.0.1","v4.0.1")
        self.assertNotEqual(r.returncode,0)
        self.assertFalse(o)

    def test_no_downgrade(self):
        r,o,_=self.invoke("v4.0.1","v2.0.9")
        self.assertNotEqual(r.returncode,0)
        self.assertFalse(o)

    def test_api_error(self):
        r,o,_=self.invoke("v2.0.11",fail=True)
        self.assertNotEqual(r.returncode,0)
        self.assertFalse(o)

    def test_bad_latest(self):
        r,o,_=self.invoke("latest")
        self.assertNotEqual(r.returncode,0)
        self.assertFalse(o)

if __name__ == "__main__":
    unittest.main()
