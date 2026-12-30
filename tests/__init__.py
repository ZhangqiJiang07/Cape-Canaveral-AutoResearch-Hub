"""Test setup: tests never touch the real ~/.cape (every run gets its own CAPE_HOME), and git commits made by the
code under test get a throwaway identity."""
import os
import tempfile

os.environ["CAPE_HOME"] = tempfile.mkdtemp(prefix="cape-test-home-")
for k, v in {"GIT_AUTHOR_NAME": "cape-test", "GIT_AUTHOR_EMAIL": "cape-test@example.invalid",
             "GIT_COMMITTER_NAME": "cape-test", "GIT_COMMITTER_EMAIL": "cape-test@example.invalid"}.items():
    os.environ[k] = v
