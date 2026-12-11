#include "stderr_log.h"

#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

void log2file(char* filename, char* format, ...);

static void
log_via_va_list(const char* format, ...)
{
    va_list args;

    va_start(args, format);
    stderr_vlog(format, args);
    va_end(args);
}

int main(void)
{
    FILE* capture = tmpfile();
    int saved_stderr = dup(STDERR_FILENO);
    char *long_message, *output, *line;
    size_t len;
    int count = 0;

    assert(capture && saved_stderr >= 0);
    assert(setenv("TZ", "UTC", 1) == 0);
    tzset();
    assert(dup2(fileno(capture), STDERR_FILENO) >= 0);

    long_message = malloc(10001);
    assert(long_message);
    memset(long_message, 'x', 10000);
    long_message[10000] = '\0';

    errno = EIO;
    stderr_log("first %s\nsecond\n", "line");
    assert(errno == EIO);
    stderr_perror("operation");
    assert(errno == EIO);
    log_via_va_list("no trailing newline");
    stderr_log("%s", long_message);
    log2file("/dev/null/not-a-log", "fallback message %d", 42);
    fflush(stderr);
    assert(fseek(capture, 0, SEEK_END) == 0);
    len = (size_t)ftell(capture);
    rewind(capture);
    output = malloc(len + 1);
    assert(output && fread(output, 1, len, capture) == len);
    output[len] = '\0';
    line = output;
    while (*line) {
        char* end = strchr(line, '\n');
        assert(end && end - line >= 25);
        assert(line[4] == '-' && line[7] == '-' && line[10] == 'T');
        assert(line[13] == ':' && line[16] == ':');
        assert(strncmp(line + 19, "+0000 ", 6) == 0);
        count++;
        if (count == 1) {
            assert(strncmp(line + 25, "first line", 10) == 0);
        }
        if (count == 2) {
            assert(strncmp(line + 25, "second", 6) == 0);
        }
        if (count == 3) {
            char* error = strstr(line + 25, strerror(EIO));
            assert(error && error < end);
        }
        if (count == 4) {
            assert(strncmp(line + 25, "no trailing newline", 19) == 0);
        }
        if (count == 5) {
            assert(end - (line + 25) == 10000);
        }
        if (count == 6) {
            assert(strncmp(line + 25, "Unable to open ", 15) == 0);
        }
        if (count == 7) {
            assert(strncmp(line + 25, "fallback message 42", 19) == 0);
        }
        line = end + 1;
    }
    assert(count == 7);
    assert(dup2(saved_stderr, STDERR_FILENO) >= 0);
    close(saved_stderr);
    fclose(capture);
    free(output);
    free(long_message);
    puts("stderr logging tests passed");
    return 0;
}
