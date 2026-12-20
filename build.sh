#!/bin/sh
# Portable sequential build. Keep developer and diagnostic objects separate.
set -eu
if [ "$#" -ne 0 ]; then
    echo "usage: $0" >&2
    exit 2
fi
cd "$(dirname "$0")/competition/c"
exec make -B -j4 MODE=competition BINDIR=bin/competition CC="${CC:-cc}" \
    OPTFLAGS="-O3 -DNDEBUG" all
