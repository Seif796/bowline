#!/usr/bin/env python3
# __main__.py - so "python -m bowline_language file.bow" is the same as "bowline
# file.bow". It is here for the computer where pip put bowline.exe somewhere the
# PATH does not look, which is what a Windows install of Python from the Store
# does: the launcher lands in the user's Scripts folder, and the folder is not on
# the PATH until it is added by hand. Python itself is always on the PATH.

import sys

from .cli import main

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
