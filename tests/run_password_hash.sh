#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
test_dir=$(mktemp -d)
trap 'rm -f "$test_dir/password_hash"; rmdir "$test_dir"' EXIT

gcc -Wall -O -g -DHAVE_CONFIG_H -Iinclude -Wno-error=implicit-function-declaration \
    -m32 -std=gnu17 -ffunction-sections -fdata-sections \
    tests/password_hash.c src/player.c src/wiz.c src/predicates.c \
    src/hashtab.c src/stringutil.c -Wl,--gc-sections \
    -o "$test_dir/password_hash" -lcrypt
"$test_dir/password_hash"
