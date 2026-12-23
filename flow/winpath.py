import os
import re
from pathlib import Path

WIN_HOME = Path(os.environ.get("OFX_WIN_HOME") or f"/mnt/c/Users/{Path.home().name}")
WIN_WORK = WIN_HOME / "open-dfx-xc7-vivado"


def win_path(path):
    return re.sub(r"^/mnt/([a-z])(?=/)", lambda m: m.group(1).upper() + ":", str(path))
