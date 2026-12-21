#!/bin/sh
# SAT Competition sequential interface. The runner supplies resource limits.
set -eu
if [ "$#" -ne 2 ] || [ ! -f "$1" ] || [ ! -d "$2" ]; then
    echo "usage: $0 INPUT.cnf OUTPUT_DIRECTORY" >&2
    exit 2
fi
exec "$(dirname "$0")/competition/c/bin/competition/bsat" \
    --profile competition-adaptive --quiet --binary-proof --proof "$2/proof.out" -- "$1"
