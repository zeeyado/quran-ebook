#!/bin/sh
# What a build needs from the system, beyond the Python packages:
#
#   Java     epubcheck is a Java program
#
# and nothing else. Until 2026-12 the cover picture was drawn through the
# machine's text libraries (Pango, HarfBuzz's subsetter), which this script
# installed; the builder now draws it itself with the pinned packages, so
# that no library of the machine takes part in a book.
#
# This script looks first and installs only what the machine lacks, and it
# says which it was. A machine that has everything spends a second here.
#
#   sh scripts/ci_system_setup.sh            Java
#   sh scripts/ci_system_setup.sh --no-java  for a job that runs no epubcheck
#                                            (nothing is needed then)
#
# For Debian and Ubuntu (apt). Run it after the Python packages are in: it
# ends by drawing nothing but loading the packages the cover is drawn with,
# which fails loudly when one is missing.
set -eu

want_java=1
[ "${1:-}" = "--no-java" ] && want_java=0

missing=""
if [ "$want_java" = 1 ] && ! command -v java > /dev/null 2>&1; then
    missing="$missing default-jre-headless"
fi

if [ -n "$missing" ]; then
    echo "not on this machine, installing:$missing"
    sudo=""
    [ "$(id -u)" -ne 0 ] && sudo="sudo"
    # With the package lists the machine has; with fresh lists only when
    # those are too old to find a package.
    # shellcheck disable=SC2086
    if ! $sudo apt-get install -y -qq --no-install-recommends $missing > /dev/null 2>&1; then
        $sudo apt-get update -qq
        # shellcheck disable=SC2086
        $sudo apt-get install -y -qq --no-install-recommends $missing
    fi
else
    echo "nothing to install: this machine has all of it"
fi

python -c "import uharfbuzz, fitz; print('the cover is drawn with: HarfBuzz', uharfbuzz.version_string(), '(the package uharfbuzz', uharfbuzz.__version__ + ') and PyMuPDF', fitz.VersionBind)"
if [ "$want_java" = 1 ]; then
    java -version 2>&1 | head -1
fi
