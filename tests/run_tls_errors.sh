#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
test_dir=$(mktemp -d)
trap 'rm -f "$test_dir/cert.pem" "$test_dir/key.pem" "$test_dir/tls_errors"; rmdir "$test_dir"' EXIT

openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
    -keyout "$test_dir/key.pem" -out "$test_dir/cert.pem" >/dev/null 2>&1
gcc -Wall -O -g -DHAVE_CONFIG_H -Iinclude -Wno-error=implicit-function-declaration \
    -m32 -std=gnu17 -ffunction-sections -fdata-sections tests/tls_errors.c src/stderr_log.c \
    -Wl,--gc-sections -o "$test_dir/tls_errors" -lssl -lcrypto -l:libz.so.1
"$test_dir/tls_errors" "$test_dir/cert.pem" "$test_dir/key.pem"
