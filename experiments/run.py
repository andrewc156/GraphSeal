"""Installed runner, with the same flags as graphseal benchmark."""

import sys

from graphseal.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["benchmark", *sys.argv[1:]]))
