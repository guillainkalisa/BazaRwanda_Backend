#!/usr/bin/env python
import os
import sys


def main():
    # `devdb` starts the development database, so it must run before the settings ask for one.
    if sys.argv[1:2] == ["devdb"]:
        from baza.devdb import main as devdb

        return devdb(sys.argv[2:])
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
