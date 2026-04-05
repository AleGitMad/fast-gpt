#!/usr/bin/env python3
"""fast-gpt — ultra-lightweight AI chat for Linux desktop."""

import sys
import os

# Ensure the project root is in the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fast_gpt.app import FastGPTApp


def main() -> int:
    app = FastGPTApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
