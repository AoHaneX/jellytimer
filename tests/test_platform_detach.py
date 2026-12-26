"""Starting the application outside the job object of an assistant's host."""

import os
import signal
import subprocess
import sys

import pytest

from jellytimer.platform.detach import spawn_outside_job

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="job objects are a Windows feature")


def parent_of(pid: int) -> int:
    script = f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').ParentProcessId"
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=60)
    return int(done.stdout.strip())


def test_the_program_is_a_child_of_the_shell_not_of_the_process_whose_job_may_kill_it():
    pid = spawn_outside_job([sys.executable, "-c", "import time; time.sleep(30)"])
    if pid is None:
        pytest.skip("no desktop shell in this session")
    try:
        assert parent_of(pid) not in (os.getpid(), 0)
    finally:
        os.kill(pid, signal.SIGTERM)
