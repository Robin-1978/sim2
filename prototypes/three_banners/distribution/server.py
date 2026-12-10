"""Frozen entry point for the local Three Banners world server."""

import argparse

from sim2.api.rts import add_rts_command, run_rts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="sim2")
    add_rts_command(parser.add_subparsers(required=True))
    run_rts(parser.parse_args())
