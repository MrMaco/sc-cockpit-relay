#!/usr/bin/env python3
"""Update Star Citizen bindings. Without options: only show. With --apply: write.
See bridge/bindings.py and bindings/sticks.yaml."""
import sys

from bridge.bindings import main

if __name__ == "__main__":
    sys.exit(main())
