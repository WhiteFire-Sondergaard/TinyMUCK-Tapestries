#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
root=$(pwd)

input='#include "z.h"
#include "a.h"
void f(int x){if(x) x++; else x--;}'
expected='#include "z.h"
#include "a.h"
void f(int x)
{
    if (x) {
        x++;
    } else {
        x--;
    }
}'

for file in src/game.c include/db.h tests/tls_errors.c; do
    actual=$(printf '%s\n' "$input" | clang-format --style=file \
        --fallback-style=none --assume-filename="$root/$file")
    if [ "$actual" != "$expected" ]; then
        printf 'Unexpected clang-format output for %s:\n%s\n' "$file" "$actual" >&2
        exit 1
    fi
done

printf '%s\n' 'clang-format style discovery passed'
