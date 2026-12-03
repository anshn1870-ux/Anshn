"""Entry point: no arguments -> desktop window, otherwise command line."""
import multiprocessing
import sys


def run():
    multiprocessing.freeze_support()
    if len(sys.argv) > 1:
        from .cli import main
        sys.exit(main())
    from .gui import main
    main()


if __name__ == "__main__":
    run()
