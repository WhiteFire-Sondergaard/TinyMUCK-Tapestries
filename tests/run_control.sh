#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
test_dir=$(mktemp -d)
trap 'rm -f "$test_dir/control"; rmdir "$test_dir"' EXIT

gcc -Wall -Wextra -Werror -m32 -std=gnu17 -DHAVE_CONFIG_H -Iinclude \
    tests/control.c src/control.c -Wl,--wrap=getsockopt -o "$test_dir/control"
"$test_dir/control"
