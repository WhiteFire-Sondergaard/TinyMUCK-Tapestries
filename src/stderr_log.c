#include "stderr_log.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

void stderr_vlog(const char* format, va_list args)
{
    int saved_errno = errno;
    char stack_buffer[4096], timestamp[40];
    char *message = stack_buffer, *allocated = NULL, *line, *end;
    int length;
    va_list copy;
    time_t now;
    struct tm tm;

    va_copy(copy, args);
    length = vsnprintf(stack_buffer, sizeof stack_buffer, format, copy);
    va_end(copy);
    if (length < 0) {
        message = "stderr message formatting failed";
    } else if ((size_t)length >= sizeof stack_buffer) {
        message = allocated = malloc((size_t)length + 1);
        if (message) {
            va_copy(copy, args);
            errno = saved_errno;
            if (vsnprintf(message, (size_t)length + 1, format, copy) < 0) {
                free(message);
                allocated = NULL;
                message = "stderr message formatting failed";
            }
            va_end(copy);
        } else {
            message = stack_buffer;
            memcpy(stack_buffer + sizeof stack_buffer - sizeof " [truncated]",
                " [truncated]", sizeof " [truncated]");
        }
    }

    now = time(NULL);
    if (!localtime_r(&now, &tm) || !strftime(timestamp, sizeof timestamp, "%Y-%m-%dT%H:%M:%S%z", &tm)) {
        snprintf(timestamp, sizeof timestamp, "time-unavailable");
    }

    flockfile(stderr);
    line = message;
    do {
        end = strchr(line, '\n');
        fprintf(stderr, "%s ", timestamp);
        if (end) {
            fwrite(line, 1, (size_t)(end - line), stderr);
            fputc('\n', stderr);
            line = end + 1;
        } else {
            fputs(line, stderr);
            fputc('\n', stderr);
            break;
        }
    } while (*line);
    funlockfile(stderr);

    free(allocated);
    errno = saved_errno;
}

void stderr_log(const char* format, ...)
{
    va_list args;

    va_start(args, format);
    stderr_vlog(format, args);
    va_end(args);
}

void stderr_perror(const char* message)
{
    int saved_errno = errno;

    if (message && *message) {
        stderr_log("%s: %s", message, strerror(saved_errno));
    } else {
        stderr_log("%s", strerror(saved_errno));
    }
    errno = saved_errno;
}
