#!/bin/sh
# What a build needs from the system, beyond the Python packages:
#
#   Pango and HarfBuzz's subsetter   the cover picture is drawn with them
#                                    (WeasyPrint loads them when it starts)
#   Java                             epubcheck is a Java program
#
# This script looks first and installs only what the machine lacks, and it
# says which it was. A machine that has everything spends a second here.
#
# Why it exists: until 2026-12-01 every machine of every run installed 69
# system packages in 30 to 45 seconds. 55 of them were developer headers
# that nothing here uses; of the rest, Pango was on the machine already,
# and only HarfBuzz's subsetter and a Java were really taken from the
# install.
#
#   sh scripts/ci_system_setup.sh            Pango, the subsetter, Java
#   sh scripts/ci_system_setup.sh --no-java  for a job that runs no epubcheck
#
# For Debian and Ubuntu (apt). Run it after the Python packages are in: it
# ends by loading WeasyPrint, which fails loudly when a library is missing.
set -eu

want_java=1
[ "${1:-}" = "--no-java" ] && want_java=0

have_lib() {
    ldconfig -p 2> /dev/null | grep -q "$1"
}

missing=""
have_lib "libpango-1.0.so.0" || missing="$missing libpango-1.0-0"
have_lib "libpangoft2-1.0.so.0" || missing="$missing libpangoft2-1.0-0"
have_lib "libharfbuzz-subset.so.0" || missing="$missing libharfbuzz-subset0"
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

python -c "import weasyprint; print('WeasyPrint', weasyprint.__version__, 'loads: Pango is there')"
python -c "from weasyprint.text.ffi import harfbuzz_subset; import sys; print('HarfBuzz subsetter:', 'there' if harfbuzz_subset else 'MISSING'); sys.exit(0 if harfbuzz_subset else 1)"
if [ "$want_java" = 1 ]; then
    java -version 2>&1 | head -1
fi
