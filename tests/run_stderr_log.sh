#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
test_dir=$(mktemp -d)
trap 'rm -f "$test_dir/stderr_log"; rmdir "$test_dir"' EXIT

gcc -Wall -Wextra -Werror -m32 -std=gnu17 -DHAVE_CONFIG_H -Iinclude \
    -ffunction-sections -fdata-sections tests/stderr_log.c src/stderr_log.c src/log.c \
    -Wl,--gc-sections -o "$test_dir/stderr_log"
"$test_dir/stderr_log"
