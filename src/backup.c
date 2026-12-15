#define _GNU_SOURCE
#include "config.h"
#include "control.h"
#include "stderr_log.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int copy_file(int input, const char* target)
{
    int output = open(target, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (output < 0) {
        return 0;
    }
    char buffer[65536];
    ssize_t count;
    int saved = 1;
    while ((count = read(input, buffer, sizeof(buffer))) != 0) {
        if (count < 0) {
            if (errno == EINTR) {
                continue;
            }
            saved = 0;
            break;
        }
        ssize_t offset = 0;
        while (offset < count) {
            ssize_t written = write(output, buffer + offset, count - offset);
            if (written < 0 && errno == EINTR) {
                continue;
            }
            if (written <= 0) {
                if (!written) {
                    errno = EIO;
                }
                saved = 0;
                break;
            }
            offset += written;
        }
        if (!saved) {
            break;
        }
    }
    if (fsync(output) < 0) {
        saved = 0;
    }
    if (close(output) < 0) {
        saved = 0;
    }
    return saved;
}

static int copy_link(const char* source, const char* target, unsigned depth)
{
    char link[PATH_MAX], parts[PATH_MAX], resolved[PATH_MAX], root[PATH_MAX];
    ssize_t size = readlink(source, link, sizeof(link));
    if (size < 0) {
        return 0;
    }
    if (size >= (ssize_t)sizeof(link)) {
        errno = ENAMETOOLONG;
        return 0;
    }
    link[size] = '\0';
    if (!depth || link[0] == '/') {
        errno = EPERM;
        return 0;
    }
    strcpy(parts, link);
    int level = depth;
    char* state;
    for (char* part = strtok_r(parts, "/", &state); part; part = strtok_r(NULL, "/", &state)) {
        if (!strcmp(part, "..")) {
            if (--level < 0) {
                errno = EPERM;
                return 0;
            }
        } else if (strcmp(part, ".")) {
            level++;
        }
    }
    if (!realpath(source, resolved)) {
        return 0;
    }
    struct stat info;
    if (stat(resolved, &info) < 0) {
        return 0;
    }
    if (!S_ISREG(info.st_mode)) {
        errno = EINVAL;
        return 0;
    }
    const char* trees[] = { "data", "muf" };
    for (unsigned i = 0; i < sizeof(trees) / sizeof(*trees); i++) {
        if (!realpath(trees[i], root)) {
            return 0;
        }
        size_t length = strlen(root);
        if (!strncmp(resolved, root, length) && resolved[length] == '/') {
            return symlink(link, target) == 0;
        }
    }
    errno = EPERM;
    return 0;
}

static int copy_tree(const char* source, const char* target, unsigned depth)
{
    if (depth > 32) {
        errno = ELOOP;
        return 0;
    }
    struct stat info;
    if (lstat(source, &info) < 0) {
        stderr_perror(source);
        return 0;
    }
    if (S_ISLNK(info.st_mode)) {
        int saved = copy_link(source, target, depth);
        if (!saved) {
            stderr_perror(source);
        }
        return saved;
    }
    int fd = open(source, O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) {
        stderr_perror(source);
        return 0;
    }
    int saved = 0;
    if (fstat(fd, &info) == 0) {
        if (S_ISREG(info.st_mode)) {
            saved = copy_file(fd, target);
        } else if (S_ISDIR(info.st_mode) && mkdir(target, 0700) == 0) {
            DIR* directory = fdopendir(fd);
            if (directory) {
                saved = 1;
                struct dirent* entry;
                while (1) {
                    errno = 0;
                    entry = readdir(directory);
                    if (!entry) {
                        if (errno) {
                            saved = 0;
                        }
                        break;
                    }
                    if (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")) {
                        continue;
                    }
                    char from[PATH_MAX], to[PATH_MAX];
                    if (snprintf(from, sizeof(from), "%s/%s", source, entry->d_name) >= (int)sizeof(from)
                        || snprintf(to, sizeof(to), "%s/%s", target, entry->d_name) >= (int)sizeof(to)) {
                        errno = ENAMETOOLONG;
                        saved = 0;
                        break;
                    }
                    if (!copy_tree(from, to, depth + 1)) {
                        saved = 0;
                        break;
                    }
                }
                if (closedir(directory) < 0) {
                    saved = 0;
                }
                fd = -1;
                int output = open(target, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
                if (output < 0) {
                    saved = 0;
                } else {
                    if (fsync(output) < 0) {
                        saved = 0;
                    }
                    if (close(output) < 0) {
                        saved = 0;
                    }
                }
            }
        } else {
            errno = EINVAL;
        }
    }
    if (fd >= 0 && close(fd) < 0) {
        saved = 0;
    }
    if (!saved) {
        stderr_perror(source);
    }
    return saved;
}

int backup_stage_files(const char* directory, const char* database)
{
    if (mkdir(directory, 0700) < 0) {
        stderr_perror(directory);
        return 0;
    }
    char target[PATH_MAX];
    if (snprintf(target, sizeof(target), "%s/files", directory) >= (int)sizeof(target)) {
        errno = ENAMETOOLONG;
        stderr_perror(directory);
        return 0;
    }
    if (mkdir(target, 0700) < 0) {
        stderr_perror(target);
        return 0;
    }
    const char* sources[] = { database, "data", "muf" };
    const char* names[] = { "database.db", "files/data", "files/muf" };
    for (unsigned i = 0; i < sizeof(sources) / sizeof(*sources); i++) {
        if (snprintf(target, sizeof(target), "%s/%s", directory, names[i]) >= (int)sizeof(target)) {
            errno = ENAMETOOLONG;
            stderr_perror(directory);
            return 0;
        }
        if (!copy_tree(sources[i], target, 0)) {
            return 0;
        }
    }
    snprintf(target, sizeof(target), "%s/files/data", directory);
    if (!sync_parent_directory(target)) {
        stderr_perror(directory);
        return 0;
    }
    snprintf(target, sizeof(target), "%s/database.db", directory);
    if (!sync_parent_directory(target) || !sync_parent_directory(directory)) {
        stderr_perror(directory);
        return 0;
    }
    return 1;
}
