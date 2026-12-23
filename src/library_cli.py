"""Entry point for local, model-independent transcript operations."""
import os
import subprocess
import sys

from apps.cli.library import main

if __name__ == "__main__":
    os.umask(0o077)
    try:
        main(sys.argv[1], sys.argv[2:])
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"[ERROR] {error}")
