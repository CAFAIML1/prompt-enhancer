"""Backwards-compatible entry point shim for Prompt Enhancer v2."""

import sys

from prompt_enhancer.app import main

if __name__ == "__main__":
    sys.exit(main())
