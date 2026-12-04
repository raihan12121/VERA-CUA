"""PyInstaller entry point for the bundled Windows runtime."""

from vera_cua.runtime import main


if __name__ == "__main__":
    raise SystemExit(main())
