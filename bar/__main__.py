import sys

from _common import setup_logging


def launch() -> int:
    log, log_path = setup_logging("bar", "hardware-bar.log")
    log.info("launch argv=%s log=%s", sys.argv[1:], log_path)

    # Give USB a head start while Qt and the hardware monitors load.
    if "--ct-startup" in sys.argv:
        from .deck import start_at_login
        start_at_login()

    from .main import main
    return main()


if __name__ == "__main__":
    sys.exit(launch())
