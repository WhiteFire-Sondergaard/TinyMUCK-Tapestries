#define _GNU_SOURCE
#include "config.h"
#include "db.h"
#include "externs.h"
#include "control.h"
#include "stderr_log.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#define CONTROL_SOCKET "run/control.sock"
#define CONTROL_RESULT "run/control.shutdown"
#define CONTROL_CLIENTS 8
#define CONTROL_HISTORY 64

extern int shutdown_flag, restart_flag;

struct control_client {
    int fd;
    time_t deadline;
};

struct control_job {
    char id[33];
    char verb[24];
    const char* state;
    const char* detail;
};

static int listener = -1, lockfd = -1, shutdown_client = -1;
static struct control_client clients[CONTROL_CLIENTS];
static struct control_job history[CONTROL_HISTORY];
static unsigned next_job;
static struct control_job* shutdown_job;
static dev_t socket_dev;
static ino_t socket_ino;

int sync_parent_directory(const char* path)
{
    char parent[PATH_MAX];
    if (strlen(path) >= sizeof(parent)) {
        errno = ENAMETOOLONG;
        return 0;
    }
    strcpy(parent, path);
    char* slash = strrchr(parent, '/');
    if (slash == parent) {
        parent[1] = '\0';
    } else if (slash) {
        *slash = '\0';
    } else {
        strcpy(parent, ".");
    }
    int fd = open(parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) {
        return 0;
    }
    int saved = fsync(fd) == 0;
    if (close(fd) < 0) {
        saved = 0;
    }
    return saved;
}

static time_t monotime(void)
{
    struct timespec value;
    if (clock_gettime(CLOCK_MONOTONIC, &value) < 0) {
        perror("control clock");
        exit(1);
    }
    return value.tv_sec;
}

static int private_path(const char* path, int directory)
{
    struct stat info;
    if (lstat(path, &info) < 0) {
        return 0;
    }
    if (info.st_uid != geteuid() || (info.st_mode & 077)
        || (directory ? !S_ISDIR(info.st_mode) : !S_ISREG(info.st_mode))) {
        errno = EPERM;
        return 0;
    }
    return 1;
}

static int response(char* buffer, size_t size, const struct control_job* job)
{
    return snprintf(buffer, size, "MUCKCTL 1 %s %s %s pid=%ld %s\n",
        job->id, job->verb, job->state, (long)getpid(), job->detail);
}

static void reply(int fd, const struct control_job* job)
{
    char buffer[512];
    int size = response(buffer, sizeof(buffer), job);
    if (send(fd, buffer, size, MSG_DONTWAIT | MSG_NOSIGNAL) != size) {
        log_status("CONTROL: reply delivery failed for %s; query request status\n", job->id);
    }
}

int control_open(void)
{
    struct sockaddr_un address = { .sun_family = AF_UNIX };
    struct stat info;
    for (int i = 0; i < CONTROL_CLIENTS; i++) {
        clients[i].fd = -1;
    }
    if ((mkdir("run", 0700) < 0 && errno != EEXIST) || !private_path("run", 1)) {
        goto failed;
    }
    lockfd = open("run/control.lock", O_RDWR | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (lockfd < 0 || !private_path("run/control.lock", 0)
        || flock(lockfd, LOCK_EX | LOCK_NB) < 0) {
        goto failed;
    }
    strcpy(address.sun_path, CONTROL_SOCKET);
    if (lstat(CONTROL_SOCKET, &info) == 0) {
        if (!S_ISSOCK(info.st_mode) || info.st_uid != geteuid() || (info.st_mode & 077)) {
            errno = EPERM;
            goto failed;
        }
        int probe = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
        if (probe < 0) {
            goto failed;
        }
        int connected = connect(probe, (struct sockaddr*)&address, sizeof(address));
        int error = errno;
        close(probe);
        if (connected == 0 || (error != ECONNREFUSED && error != ENOENT)) {
            errno = connected == 0 ? EADDRINUSE : error;
            goto failed;
        }
        if (unlink(CONTROL_SOCKET) < 0) {
            goto failed;
        }
    } else if (errno != ENOENT) {
        goto failed;
    }
    listener = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (listener < 0 || listener >= FD_SETSIZE) {
        goto failed;
    }
    mode_t mask = umask(077);
    int bound = bind(listener, (struct sockaddr*)&address, sizeof(address));
    umask(mask);
    if (bound < 0 || chmod(CONTROL_SOCKET, 0600) < 0
        || lstat(CONTROL_SOCKET, &info) < 0 || listen(listener, CONTROL_CLIENTS) < 0) {
        goto failed;
    }
    socket_dev = info.st_dev;
    socket_ino = info.st_ino;
    return 1;
failed:
    stderr_perror("local control channel");
    control_close();
    return 0;
}

void control_select(fd_set* input, int* maxfd, struct timeval* timeout)
{
    if (listener < 0) {
        return;
    }
    FD_SET(listener, input);
    if (listener >= *maxfd) {
        *maxfd = listener + 1;
    }
    time_t now = monotime();
    for (int i = 0; i < CONTROL_CLIENTS; i++) {
        if (clients[i].fd < 0) {
            continue;
        }
        if (clients[i].deadline <= now) {
            close(clients[i].fd);
            clients[i].fd = -1;
            continue;
        }
        FD_SET(clients[i].fd, input);
        if (clients[i].fd >= *maxfd) {
            *maxfd = clients[i].fd + 1;
        }
        if (timeout->tv_sec > 1) {
            timeout->tv_sec = 1;
            timeout->tv_usec = 0;
        }
    }
}

static int valid_id(const char* id)
{
    return strlen(id) == 32 && strspn(id, "0123456789abcdef") == 32;
}

static struct control_job* find_job(const char* id)
{
    for (int i = 0; i < CONTROL_HISTORY; i++) {
        if (!strcmp(history[i].id, id)) {
            return &history[i];
        }
    }
    return NULL;
}

static void command(int fd)
{
    char buffer[256], magic[16], version[8], id[33], verb[24], extra;
    ssize_t size = recv(fd, buffer, sizeof(buffer) - 1, MSG_TRUNC | MSG_DONTWAIT);
    if (size < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) {
        return;
    }
    struct control_job result = {
        .id = "00000000000000000000000000000000",
        .verb = "error",
        .state = "failed",
        .detail = "invalid-request"
    };
    if (size <= 0) {
        return;
    }
    if (size >= (ssize_t)sizeof(buffer) || buffer[size - 1] != '\n' || memchr(buffer, '\0', size)) {
        reply(fd, &result);
        return;
    }
    buffer[size] = '\0';
    for (ssize_t i = 0; i < size; i++) {
        if ((buffer[i] < ' ' || buffer[i] > '~') && !(i == size - 1 && buffer[i] == '\n')) {
            reply(fd, &result);
            return;
        }
    }
    if (sscanf(buffer, "%15s %7s %32s %23s %c", magic, version, id, verb, &extra) != 4
        || strcmp(magic, "MUCKCTL") || strcmp(version, "1") || !valid_id(id)) {
        reply(fd, &result);
        return;
    }
    char canonical[96];
    snprintf(canonical, sizeof(canonical), "MUCKCTL 1 %s %s\n", id, verb);
    if (strcmp(buffer, canonical)) {
        reply(fd, &result);
        return;
    }
    strcpy(result.id, id);
    strcpy(result.verb, verb);
    if (!strcmp(verb, "query")) {
        struct control_job* job = find_job(id);
        if (job) {
            reply(fd, job);
            return;
        }
        result.detail = "unknown-request";
    } else if (!strcmp(verb, "status")) {
        result.state = "completed";
        result.detail = shutdown_flag ? "shutting-down capabilities=status,shutdown,backup,query,backup-filter-v1"
                                      : "ready capabilities=status,shutdown,backup,query,backup-filter-v1";
    } else if (!strcmp(verb, "backup") || !strcmp(verb, "backup-filtered")) {
        struct control_job* job = find_job(id);
        if (job) {
            if (strcmp(job->verb, verb)) {
                result.detail = "request-id-conflict";
                reply(fd, &result);
            } else {
                reply(fd, job);
            }
            return;
        }
        if (shutdown_flag) {
            result.detail = "shutting-down";
        } else {
            job = &history[next_job++ % CONTROL_HISTORY];
            *job = result;
            job->state = "accepted";
            job->detail = "ok";
            reply(fd, job);
            job->state = "running";
            reply(fd, job);
            char directory[80];
            snprintf(directory, sizeof(directory), "run/backup-%s", id);
            int saved = backup_database_checked(directory);
            job->state = saved ? "completed" : "failed";
            job->detail = saved ? "snapshot-ready" : "snapshot-failed";
            reply(fd, job);
            return;
        }
    } else if (!strcmp(verb, "shutdown")) {
        struct control_job* job = find_job(id);
        if (job) {
            if (strcmp(job->verb, verb)) {
                result.detail = "request-id-conflict";
                reply(fd, &result);
            } else {
                reply(fd, job);
            }
            return;
        }
        if (shutdown_job || shutdown_flag) {
            result.detail = "shutting-down";
        } else {
            job = &history[next_job++ % CONTROL_HISTORY];
            *job = result;
            job->state = "accepted";
            job->detail = "ok";
            reply(fd, job);
            job->state = "running";
            reply(fd, job);
            shutdown_job = job;
            shutdown_client = fd;
            shutdown_flag = 1;
            restart_flag = 0;
            log_status("CONTROL: shutdown requested by local UID %ld, request %s\n",
                (long)geteuid(), id);
            return;
        }
    } else {
        result.detail = "unsupported-command";
    }
    reply(fd, &result);
}

void local_control_dispatch(fd_set* input)
{
    for (int i = 0; i < CONTROL_CLIENTS; i++) {
        int fd = clients[i].fd;
        if (fd >= 0 && FD_ISSET(fd, input)) {
            command(fd);
            if (fd != shutdown_client) {
                close(fd);
            }
            clients[i].fd = -1;
        }
    }
    if (listener >= 0 && !shutdown_flag && FD_ISSET(listener, input)) {
        int fd = accept4(listener, NULL, NULL, SOCK_NONBLOCK | SOCK_CLOEXEC);
        if (fd < 0) {
            if (errno != EAGAIN && errno != EINTR) {
                stderr_perror("control accept");
            }
            return;
        }
        struct ucred peer;
        socklen_t size = sizeof(peer);
        if (fd >= FD_SETSIZE || getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &size) < 0
            || size != sizeof(peer) || peer.uid != geteuid()) {
            log_status("CONTROL: rejected unauthenticated or different-UID connection\n");
            close(fd);
            return;
        }
        for (int i = 0; i < CONTROL_CLIENTS; i++) {
            if (clients[i].fd < 0) {
                clients[i].fd = fd;
                clients[i].deadline = monotime() + 5;
                return;
            }
        }
        close(fd);
    }
}

int control_shutdown_result(int saved)
{
    if (!shutdown_job) {
        return saved;
    }
    shutdown_job->state = saved ? "completed" : "failed";
    shutdown_job->detail = saved ? "ok" : "save-failed";
    char temporary[] = "run/.control-result-XXXXXX";
    char buffer[512];
    int size = response(buffer, sizeof(buffer), shutdown_job);
    int fd = mkstemp(temporary);
    int recorded = 0;
    int published = 0;
    if (fd >= 0) {
        int written = write(fd, buffer, size) == size && fsync(fd) == 0;
        if (close(fd) < 0) {
            written = 0;
        }
        if (written && rename(temporary, CONTROL_RESULT) == 0) {
            published = 1;
            recorded = sync_parent_directory(CONTROL_RESULT);
        }
        unlink(temporary);
    }
    if (!recorded) {
        stderr_log("Could not persist the control shutdown receipt.\n");
        if (published && unlink(CONTROL_RESULT) < 0) {
            stderr_perror("remove unconfirmed shutdown receipt");
        }
        shutdown_job->state = "failed";
        shutdown_job->detail = "receipt-failed";
    }
    reply(shutdown_client, shutdown_job);
    close(shutdown_client);
    shutdown_client = -1;
    return saved && recorded;
}

void control_close(void)
{
    if (listener < 0 && lockfd < 0) {
        return;
    }
    struct stat info;
    if (listener >= 0) {
        close(listener);
        listener = -1;
    }
    if (socket_ino && lstat(CONTROL_SOCKET, &info) == 0
        && info.st_dev == socket_dev && info.st_ino == socket_ino) {
        if (unlink(CONTROL_SOCKET) < 0 && errno != ENOENT) {
            stderr_perror("remove control socket");
        }
    }
    for (int i = 0; i < CONTROL_CLIENTS; i++) {
        if (clients[i].fd >= 0) {
            close(clients[i].fd);
            clients[i].fd = -1;
        }
    }
    if (shutdown_client >= 0) {
        close(shutdown_client);
        shutdown_client = -1;
    }
    if (lockfd >= 0) {
        close(lockfd);
        lockfd = -1;
    }
}
