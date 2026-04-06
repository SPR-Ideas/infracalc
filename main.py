#!/usr/bin/env python3
"""
Backward-compatible entry point shim.
Delegates to the new infracalc package CLI.

Old usage still works:
    python main.py templates/webapp_stack.json

New usage (preferred):
    python -m infracalc templates/webapp_stack.json
"""
from infracalc.cli import main

if __name__ == "__main__":
    main()
