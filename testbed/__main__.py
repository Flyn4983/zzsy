"""`python3 -m testbed` 入口：转发到 :func:`testbed.cli.main`。"""

from __future__ import annotations

import sys

from testbed.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
