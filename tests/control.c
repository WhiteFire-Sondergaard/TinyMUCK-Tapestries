#define _GNU_SOURCE
#include "control.h"
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

int shutdown_flag, restart_flag;
static int different_user;
static int backups;

int backup_database_checked(const char* directory)
{
    assert(strstr(directory, "run/backup-") == directory);
    backups++;
    return 1;
}

void log_status(const char* format, ...)
{
    (void)format;
}

void stderr_perror(const char* message)
{
    perror(message);
}

void stderr_log(const char* format, ...)
{
    (void)format;
}

int __real_getsockopt(int fd, int level, int option, void* value, socklen_t* length);
int __wrap_getsockopt(int fd, int level, int option, void* value, socklen_t* length)
{
    int result = __real_getsockopt(fd, level, option, value, length);
    if (!result && different_user && level == SOL_SOCKET && option == SO_PEERCRED) {
        ((struct ucred*)value)->uid++;
    }
    return result;
}

static void pump(void)
{
    fd_set input;
    FD_ZERO(&input);
    int maxfd = 0;
    struct timeval timeout = { .tv_sec = 1 };
    control_select(&input, &maxfd, &timeout);
    assert(select(maxfd, &input, NULL, NULL, &timeout) >= 0);
    local_control_dispatch(&input);
}

static int connect_client(void)
{
    struct sockaddr_un address = { .sun_family = AF_UNIX };
    strcpy(address.sun_path, "run/control.sock");
    int fd = socket(AF_UNIX, SOCK_SEQPACKET, 0);
    assert(fd >= 0);
    struct timeval timeout = { .tv_sec = 2 };
    assert(setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) == 0);
    assert(connect(fd, (struct sockaddr*)&address, sizeof(address)) == 0);
    pump();
    return fd;
}

static void expect(int fd, const char* text)
{
    char buffer[513];
    ssize_t count = recv(fd, buffer, sizeof(buffer) - 1, 0);
    assert(count > 0);
    buffer[count] = '\0';
    assert(strstr(buffer, text));
}

int main(void)
{
    char temporary[] = "/tmp/muck-control-XXXXXX";
    assert(mkdtemp(temporary));
    assert(chdir(temporary) == 0);
    assert(control_open());
    struct stat info;
    assert(stat("run/control.sock", &info) == 0 && (info.st_mode & 0777) == 0600);

    different_user = 1;
    int fd = connect_client();
    char buffer[512];
    assert(recv(fd, buffer, sizeof(buffer), 0) <= 0);
    close(fd);
    different_user = 0;

    int idle = connect_client();
    fd = connect_client();
    const char* request = "MUCKCTL 1 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa status\n";
    assert(send(fd, request, strlen(request), 0) == (ssize_t)strlen(request));
    pump();
    expect(fd, "status completed");
    close(fd);
    close(idle);
    pump();

    fd = connect_client();
    memset(buffer, 'x', sizeof(buffer));
    assert(send(fd, buffer, sizeof(buffer), 0) == sizeof(buffer));
    pump();
    expect(fd, "failed pid=");
    close(fd);

    fd = connect_client();
    request = "MUCKCTL 1 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaastatus\n";
    assert(send(fd, request, strlen(request), 0) == (ssize_t)strlen(request));
    pump();
    expect(fd, "invalid-request");
    close(fd);

    fd = connect_client();
    request = "MUCKCTL 1 bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb execute-shell\n";
    assert(send(fd, request, strlen(request), 0) == (ssize_t)strlen(request));
    pump();
    expect(fd, "unsupported-command");
    close(fd);
    assert(!shutdown_flag);

    fd = connect_client();
    request = "MUCKCTL 1 dddddddddddddddddddddddddddddddd backup\n";
    assert(send(fd, request, strlen(request), 0) == (ssize_t)strlen(request));
    pump();
    expect(fd, "backup accepted");
    expect(fd, "backup running");
    expect(fd, "snapshot-ready");
    close(fd);
    fd = connect_client();
    assert(send(fd, request, strlen(request), 0) == (ssize_t)strlen(request));
    pump();
    expect(fd, "backup completed");
    assert(backups == 1 && !shutdown_flag);
    close(fd);
    fd = connect_client();
    request = "MUCKCTL 1 dddddddddddddddddddddddddddddddd shutdown\n";
    assert(send(fd, request, strlen(request), 0) == (ssize_t)strlen(request));
    pump();
    expect(fd, "request-id-conflict");
    assert(!shutdown_flag);
    close(fd);

    fd = connect_client();
    request = "MUCKCTL 1 cccccccccccccccccccccccccccccccc shutdown\n";
    assert(send(fd, request, strlen(request), 0) == (ssize_t)strlen(request));
    pump();
    expect(fd, "shutdown accepted");
    expect(fd, "shutdown running");
    assert(shutdown_flag && !restart_flag);
    assert(!control_shutdown_result(0));
    expect(fd, "shutdown failed");
    close(fd);
    FILE* receipt = fopen("run/control.shutdown", "r");
    assert(receipt && fgets(buffer, sizeof(buffer), receipt));
    assert(strstr(buffer, "save-failed"));
    fclose(receipt);
    control_close();
    assert(access("run/control.sock", F_OK) < 0);
    unlink("run/control.shutdown");
    unlink("run/control.lock");
    assert(rmdir("run") == 0);
    assert(chdir("/") == 0);
    assert(rmdir(temporary) == 0);
    puts("local control protocol passed");
    return 0;
}
