#!/usr/bin/env python3
"""Archipelago Trend — sandbox entrypoint (predicted-perps-week-01).

Perp trading for the race runs live from python/main.py on our own host
against the predicted.gg paper market. The grading sandbox is offline, so
all that happens here is relaying PREDICTED.json — the receipt that binds
this repo to the live agent — into the output directory byte for byte.
"""

import os
import sys


def relay():
    src_dir = os.environ.get("MAKEFUN_BOT_DIR", "/bot")
    dst_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    src = os.path.join(src_dir, "PREDICTED.json")
    if not os.path.isfile(src):
        print("missing receipt at %s" % src, file=sys.stderr)
        return 1
    with open(src, "rb") as fh:
        data = fh.read()
    os.makedirs(dst_dir, exist_ok=True)
    with open(os.path.join(dst_dir, "PREDICTED.json"), "wb") as fh:
        fh.write(data)
    print("Archipelago Trend receipt relayed (%d bytes)" % len(data))
    return 0


if __name__ == "__main__":
    sys.exit(relay())
