"""Validate a Herdr machine and register its local connection command."""

from dataclasses import dataclass
import os
import re
import shlex
import subprocess
from typing import Sequence


def quote_command(argv: Sequence[str]) -> str:
    # hc uses CommandLineToArgvW on Windows and a shell command on Unix.
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


@dataclass(frozen=True)
class Machine:
    executable: str
    name: str
    install: bool = False

    def __post_init__(self):
        if (not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,31}", self.name)
                or re.fullmatch(r"t[0-9]+", self.name)):
            raise ValueError("Invalid Herdr machine name.")

    def add(self, via: Sequence[str]) -> int:
        command = [self.executable, "machine", "add", "--name", self.name]
        if self.install:
            command.append("--install")
        return subprocess.call([*command, "--via", quote_command(via)])
