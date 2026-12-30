"""install.sh, in a home of its own, with stand-ins for uname, launchctl and crontab (no real timer is touched)."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = sorted(p.name for p in (ROOT / "skills").iterdir() if p.is_dir())
LAUNCHCTL = """#!/bin/bash
echo "$1" >> "$HOME/launchctl.log"
[ "$1" = bootstrap ] || exit 0
/bin/bash "$HOME/.cape/tick.sh" &
"""
CRONTAB = """#!/bin/bash
if [ "$1" = -l ]; then
    [ -e "$HOME/broken" ] && { echo "permission denied" >&2; exit 1; }
    cat "$HOME/crontab" 2>/dev/null || { echo "no crontab for you" >&2; exit 1; }
else
    cat > "$HOME/crontab.new" && mv "$HOME/crontab.new" "$HOME/crontab"
    tail -1 "$HOME/crontab" | cut -d' ' -f6- > "$HOME/line.sh"; /bin/bash "$HOME/line.sh" &
fi
"""


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "a home"               # paths with a space must work
        self.stubs = self.home / "stubs"
        self.stubs.mkdir(parents=True)

    def stub(self, name: str, text: str) -> None:
        (self.stubs / name).write_text(text)
        (self.stubs / name).chmod(0o755)

    def install(self, system: str, ok: bool = True) -> str:
        self.stub("uname", f"#!/bin/bash\necho {system}\n")
        self.stub("launchctl", LAUNCHCTL)
        self.stub("crontab", CRONTAB)
        python = Path(subprocess.check_output(["python3", "-c", "import sys; print(sys.executable)"], text=True).strip())
        env = {"HOME": str(self.home), "PATH": f"{self.stubs}:{python.parent}:/usr/bin:/bin"}
        p = subprocess.run([str(ROOT / "install.sh")], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def test_macos(self):
        self.stub("claude", "#!/bin/sh\n")
        (self.home / ".codex").mkdir()
        out = self.install("Darwin")
        self.assertEqual(os.readlink(self.home / ".local/bin/cape"), str(ROOT / "bin/cape"))
        for d in (".claude/skills", ".codex/skills"):
            self.assertEqual(sorted(p.name for p in (self.home / d).iterdir()), SKILLS)
        self.assertFalse((self.home / ".gemini").exists())
        self.assertIn("Antigravity: not found, skipped", out)
        self.assertIn("is not on your PATH", out)
        self.assertIn("is installed", out)
        self.assertTrue((self.home / ".cape/logs/last_scheduled_tick").exists())
        self.assertNotIn("\033", out)                                  # no colours when not on a terminal

    def test_again_repairs_links_and_leaves_what_is_not_ours(self):
        d = self.home / ".codex/skills"
        d.mkdir(parents=True)
        (d / SKILLS[0]).mkdir()                                        # the user's own folder of that name
        (d / SKILLS[1]).symlink_to(f"/old/clone/skills/{SKILLS[1]}")   # an older clone's
        (d / "gone").symlink_to(ROOT / "skills/gone")                  # a skill this repository no longer has
        (d / "other").symlink_to("/somewhere/else")
        for _ in range(2):
            out = self.install("Darwin")
        self.assertIn("exists and is not a link: left as it is", out)
        self.assertFalse((d / SKILLS[0]).is_symlink())
        self.assertEqual(os.readlink(d / SKILLS[1]), str(ROOT / "skills" / SKILLS[1]))
        self.assertFalse((d / "gone").is_symlink())
        self.assertTrue((d / "other").is_symlink())

    def test_a_cape_that_is_not_ours_is_not_replaced(self):
        f = self.home / ".local/bin/cape"
        f.parent.mkdir(parents=True)
        f.write_text("mine")
        self.assertNotIn("is installed.", self.install("Darwin", ok=False))
        self.assertEqual(f.read_text(), "mine")

    def test_linux_keeps_the_rest_of_the_crontab(self):
        (self.home / "crontab").write_text("0 1 * * * backup 50%\n"
                                           "* * * * * cd /x && python3 -m cape job-pool tick >> log\n")
        for _ in range(2):
            self.install("Linux")
        self.assertEqual((self.home / "crontab").read_text(),
                         "0 1 * * * backup 50%\n"
                         '* * * * * /bin/bash "$HOME/.cape/tick.sh" # cape: Job Pool timer\n')

    def test_linux_without_a_crontab_and_with_an_unreadable_one(self):
        self.install("Linux")
        self.assertEqual(len((self.home / "crontab").read_text().splitlines()), 1)
        (self.home / "crontab").write_text("keep\n")
        (self.home / "broken").touch()
        self.assertIn("could not read your crontab", self.install("Linux", ok=False))
        self.assertEqual((self.home / "crontab").read_text(), "keep\n")

    def test_another_system_is_refused(self):
        self.assertIn("not supported", self.install("MINGW64_NT", ok=False))
        self.assertFalse((self.home / ".cape").exists())


if __name__ == "__main__":
    unittest.main()
