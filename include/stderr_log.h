#ifndef STDERR_LOG_H
#define STDERR_LOG_H

#include <stdarg.h>

void stderr_log(const char *format, ...) __attribute__((format(printf, 1, 2)));
void stderr_vlog(const char *format, va_list args);
void stderr_perror(const char *message);

#endif
