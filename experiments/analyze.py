"""Regenerate a report from a saved run."""

import sys

from graphseal.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["report", *sys.argv[1:]]))
