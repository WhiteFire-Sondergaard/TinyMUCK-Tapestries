#define main netmuck_main
#define SSL_get_error test_SSL_get_error
#include "../src/interface.c"
#undef SSL_get_error
#undef main

#include <assert.h>
#include <signal.h>

int SSL_get_error(const SSL* ssl, int ret);

static int forced_error = -1;

int test_SSL_get_error(const SSL* ssl, int ret)
{
    return forced_error < 0 ? SSL_get_error(ssl, ret) : forced_error;
}

static void
nonblocking(int fd)
{
    int flags = fcntl(fd, F_GETFL);
    assert(flags >= 0);
    assert(fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0);
}

static void
make_pair(SSL_CTX* server_ctx, SSL_CTX* client_ctx,
    struct descriptor_data* server, SSL** client, int* client_fd)
{
    int fds[2];

    assert(socketpair(AF_UNIX, SOCK_STREAM, 0, fds) == 0);
    nonblocking(fds[0]);
    nonblocking(fds[1]);
    memset(server, 0, sizeof *server);
    server->descriptor = fds[0];
    server->ip_address = "192.0.2.10";
    server->ssl = SSL_new(server_ctx);
    *client = SSL_new(client_ctx);
    *client_fd = fds[1];
    assert(server->ssl && *client);
    assert(SSL_set_fd(server->ssl, fds[0]) == 1);
    assert(SSL_set_fd(*client, fds[1]) == 1);
    SSL_set_accept_state(server->ssl);
    SSL_set_connect_state(*client);
}

static void
make_tcp_pair(SSL_CTX* server_ctx, SSL_CTX* client_ctx,
    struct descriptor_data* server, SSL** client, int* client_fd)
{
    struct sockaddr_in addr;
    socklen_t len = sizeof addr;
    int listener = socket(AF_INET, SOCK_STREAM, 0);

    assert(listener >= 0);
    memset(&addr, 0, sizeof addr);
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    assert(bind(listener, (struct sockaddr*)&addr, sizeof addr) == 0);
    assert(listen(listener, 1) == 0);
    assert(getsockname(listener, (struct sockaddr*)&addr, &len) == 0);
    *client_fd = socket(AF_INET, SOCK_STREAM, 0);
    assert(*client_fd >= 0);
    assert(connect(*client_fd, (struct sockaddr*)&addr, sizeof addr) == 0);
    memset(server, 0, sizeof *server);
    server->descriptor = accept(listener, NULL, NULL);
    assert(server->descriptor >= 0);
    close(listener);
    nonblocking(server->descriptor);
    nonblocking(*client_fd);
    server->ssl = SSL_new(server_ctx);
    *client = SSL_new(client_ctx);
    assert(server->ssl && *client);
    assert(SSL_set_fd(server->ssl, server->descriptor) == 1);
    assert(SSL_set_fd(*client, *client_fd) == 1);
    SSL_set_accept_state(server->ssl);
    SSL_set_connect_state(*client);
}

static void
handshake(struct descriptor_data* server, SSL* client)
{
    int server_done = 0, client_done = 0, i;

    for (i = 0; i < 100 && (!server_done || !client_done); i++) {
        int ret, err;
        if (!client_done) {
            ERR_clear_error();
            ret = SSL_connect(client);
            if (ret == 1) {
                client_done = 1;
            } else {
                err = SSL_get_error(client, ret);
                assert(err == SSL_ERROR_WANT_READ || err == SSL_ERROR_WANT_WRITE);
            }
        }
        if (!server_done) {
            tls_begin_operation(server, "SSL_accept");
            errno = 0;
            ret = SSL_accept(server->ssl);
            err = errno;
            if (ret == 1) {
                server_done = 1;
            } else {
                err = tls_operation_error(server, "SSL_accept", ret, err);
                assert(err == SSL_ERROR_WANT_READ || err == SSL_ERROR_WANT_WRITE);
            }
        }
        if (!server_done || !client_done) {
            usleep(1000);
        }
    }
    assert(server_done && client_done);
    server->ssl_accepted = 1;
}

static void
read_log(FILE* log, char* buf, size_t size)
{
    size_t n;
    fflush(stderr);
    rewind(log);
    n = fread(buf, 1, size - 1, log);
    buf[n] = '\0';
    assert(ftruncate(fileno(log), 0) == 0);
    rewind(log);
}

int main(int argc, char** argv)
{
    SSL_CTX *server_ctx, *client_ctx, *bad_ctx;
    struct descriptor_data server, bad, eof_server, reset_server;
    SSL *client, *bad_client, *eof_client, *reset_client;
    int client_fd, bad_fd, eof_fd, reset_fd, ret, saved_errno, i;
    struct linger reset_linger = { 1, 0 };
    int old_stderr;
    FILE* log;
    char text[8192], byte;

    assert(argc == 3);
    signal(SIGPIPE, SIG_IGN);
    log = tmpfile();
    assert(log);
    old_stderr = dup(STDERR_FILENO);
    assert(old_stderr >= 0 && dup2(fileno(log), STDERR_FILENO) >= 0);

    server_ctx = SSL_CTX_new(TLS_server_method());
    client_ctx = SSL_CTX_new(TLS_client_method());
    bad_ctx = SSL_CTX_new(TLS_client_method());
    assert(server_ctx && client_ctx && bad_ctx);
    SSL_CTX_set_security_level(server_ctx, 0);
    SSL_CTX_set_security_level(client_ctx, 0);
    SSL_CTX_set_security_level(bad_ctx, 0);
    assert(SSL_CTX_use_certificate_file(server_ctx, argv[1], SSL_FILETYPE_PEM) == 1);
    assert(SSL_CTX_use_PrivateKey_file(server_ctx, argv[2], SSL_FILETYPE_PEM) == 1);
    assert(SSL_CTX_set_max_proto_version(server_ctx, TLS1_2_VERSION) == 1);
    assert(SSL_CTX_set_max_proto_version(client_ctx, TLS1_2_VERSION) == 1);
    assert(SSL_CTX_set_max_proto_version(bad_ctx, TLS1_2_VERSION) == 1);
    assert(SSL_CTX_set_cipher_list(server_ctx, "AES128-SHA") == 1);
    assert(SSL_CTX_set_cipher_list(client_ctx, "AES128-SHA") == 1);
    assert(SSL_CTX_set_cipher_list(bad_ctx, "AES256-SHA") == 1);

    make_pair(server_ctx, client_ctx, &server, &client, &client_fd);
    handshake(&server, client);
    make_pair(server_ctx, bad_ctx, &bad, &bad_client, &bad_fd);
    ERR_clear_error();
    ret = SSL_connect(bad_client);
    assert(ret < 0 && SSL_get_error(bad_client, ret) == SSL_ERROR_WANT_READ);
    tls_begin_operation(&bad, "SSL_accept");
    errno = 0;
    ret = SSL_accept(bad.ssl);
    saved_errno = errno;
    assert(ret <= 0);
    assert(tls_operation_error(&bad, "SSL_accept", ret, saved_errno) == SSL_ERROR_SSL);
    assert(bad.ssl_failed && ERR_peek_error() == 0);
    read_log(log, text, sizeof text);
    assert(strstr(text, "ip=192.0.2.10 operation=SSL_accept ret="));
    assert(strstr(text, "ip=192.0.2.10 operation=SSL_accept openssl-error="));
    assert(strstr(text, "no shared cipher"));

    /* A foreign queued error must not turn a retryable read into a failure. */
    ERR_raise(ERR_LIB_SSL, SSL_R_NO_SHARED_CIPHER);
    tls_begin_operation(&server, "SSL_read");
    assert(ERR_peek_error() == 0);
    errno = 0;
    ret = SSL_read(server.ssl, &byte, 1);
    saved_errno = errno;
    assert(ret <= 0);
    assert(tls_operation_error(&server, "SSL_read", ret, saved_errno) == SSL_ERROR_WANT_READ);
    assert(!server.ssl_failed);
    read_log(log, text, sizeof text);
    assert(strstr(text, "pre-existing-openssl-error="));
    assert(strstr(text, "no shared cipher"));
    assert(strlen(text) > 24 && text[4] == '-' && text[10] == 'T');

    assert(SSL_write(client, "x", 1) == 1);
    tls_begin_operation(&server, "SSL_read");
    assert(SSL_read(server.ssl, &byte, 1) == 1 && byte == 'x');
    assert(tls_write(&server, "y", 1) == 1);
    assert(SSL_read(client, &byte, 1) == 1 && byte == 'y');

    /* Model socket errors without depending on network timeout timing. */
    forced_error = SSL_ERROR_SYSCALL;
    for (i = 0; i < 5; i++) {
        static const int routine_errnos[] = { ECONNRESET, ETIMEDOUT, EHOSTUNREACH, ENETUNREACH, EPIPE };
        server.ssl_failed = 0;
        tls_operation_error(&server, "SSL_read", -1, routine_errnos[i]);
        assert(server.ssl_failed);
        read_log(log, text, sizeof text);
        assert(text[0] == '\0');
    }
    server.ssl_failed = 0;
    tls_operation_error(&server, "SSL_read", -1, 0);
    read_log(log, text, sizeof text);
    assert(strstr(text, "errno=0 (no system error reported)"));
    assert(!strstr(text, "Success"));
    server.ssl_failed = 0;
    tls_operation_error(&server, "SSL_write", -1, EIO);
    read_log(log, text, sizeof text);
    assert(strstr(text, "operation=SSL_write ret=-1") && strstr(text, strerror(EIO)));
    forced_error = SSL_ERROR_SSL;
    ERR_raise(ERR_LIB_SSL, SSL_R_HTTP_REQUEST);
    tls_operation_error(&server, "SSL_accept", -1, 0);
    assert(ERR_peek_error() == 0);
    read_log(log, text, sizeof text);
    assert(text[0] == '\0');
    ERR_raise(ERR_LIB_SSL, SSL_R_WRONG_VERSION_NUMBER);
    tls_operation_error(&server, "SSL_accept", -1, 0);
    read_log(log, text, sizeof text);
    assert(strstr(text, "wrong version number"));
    /* A benign error paired with another error is still reported. */
    ERR_raise(ERR_LIB_SSL, SSL_R_NO_SHARED_CIPHER);
    ERR_raise(ERR_LIB_SSL, SSL_R_UNEXPECTED_EOF_WHILE_READING);
    tls_operation_error(&server, "SSL_read", -1, ECONNRESET);
    read_log(log, text, sizeof text);
    assert(strstr(text, "ssl_error=1") && strstr(text, "no shared cipher"));
    assert(strstr(text, "unexpected eof while reading"));
    assert(!strstr(text, "errno="));
    forced_error = -1;

    make_pair(server_ctx, client_ctx, &eof_server, &eof_client, &eof_fd);
    handshake(&eof_server, eof_client);
    SSL_free(eof_client);
    close(eof_fd);
    tls_begin_operation(&eof_server, "SSL_read");
    errno = 0;
    ret = SSL_read(eof_server.ssl, &byte, 1);
    saved_errno = errno;
    assert(ret <= 0);
    assert(tls_operation_error(&eof_server, "SSL_read", ret, saved_errno) == SSL_ERROR_SSL);
    assert(eof_server.ssl_failed && ERR_peek_error() == 0);
    read_log(log, text, sizeof text);
    assert(text[0] == '\0');
    closesock(&eof_server);

    make_tcp_pair(server_ctx, client_ctx, &reset_server, &reset_client, &reset_fd);
    handshake(&reset_server, reset_client);
    assert(setsockopt(reset_fd, SOL_SOCKET, SO_LINGER,
               &reset_linger, sizeof reset_linger)
        == 0);
    SSL_free(reset_client);
    close(reset_fd);
    tls_begin_operation(&reset_server, "SSL_read");
    errno = 0;
    ret = SSL_read(reset_server.ssl, &byte, 1);
    saved_errno = errno;
    assert(ret <= 0 && saved_errno == ECONNRESET);
    assert(tls_operation_error(&reset_server, "SSL_read", ret, saved_errno) == SSL_ERROR_SYSCALL);
    assert(reset_server.ssl_failed);
    read_log(log, text, sizeof text);
    assert(text[0] == '\0');
    closesock(&reset_server);

    closesock(&bad);
    SSL_free(bad_client);
    close(bad_fd);
    assert(tls_obsolete_crypto(server.ssl));
    {
        static const struct {
            int version;
            const char* cipher;
            int obsolete;
        } cases[] = {
            { TLS1_2_VERSION, "AES128-GCM-SHA256", 1 },
            { TLS1_2_VERSION, "ECDHE-RSA-AES128-SHA", 1 },
            { TLS1_2_VERSION, "ECDHE-RSA-AES128-GCM-SHA256", 0 },
            { TLS1_2_VERSION, "DHE-RSA-CHACHA20-POLY1305", 0 },
            { TLS1_3_VERSION, NULL, 0 },
        };
        SSL_CTX* modern_ctx = SSL_CTX_new(TLS_server_method());

        assert(modern_ctx);
        assert(SSL_CTX_use_certificate_file(modern_ctx, argv[1], SSL_FILETYPE_PEM) == 1);
        assert(SSL_CTX_use_PrivateKey_file(modern_ctx, argv[2], SSL_FILETYPE_PEM) == 1);
        assert(SSL_CTX_set_dh_auto(modern_ctx, 1) == 1);
        for (i = 0; i < (int)(sizeof cases / sizeof cases[0]); i++) {
            SSL_CTX* cctx = SSL_CTX_new(TLS_client_method());
            struct descriptor_data cs;
            SSL* cc;
            int cfd;

            assert(cctx);
            assert(SSL_CTX_set_min_proto_version(cctx, cases[i].version) == 1);
            assert(SSL_CTX_set_max_proto_version(cctx, cases[i].version) == 1);
            if (cases[i].cipher) {
                assert(SSL_CTX_set_cipher_list(cctx, cases[i].cipher) == 1);
            }
            make_pair(modern_ctx, cctx, &cs, &cc, &cfd);
            handshake(&cs, cc);
            assert(tls_obsolete_crypto(cs.ssl) == cases[i].obsolete);
            closesock(&cs);
            SSL_free(cc);
            close(cfd);
            SSL_CTX_free(cctx);
        }
        SSL_CTX_free(modern_ctx);
        read_log(log, text, sizeof text);
    }
    closesock(&server);
    SSL_free(client);
    close(client_fd);
    assert(ERR_peek_error() == 0);
    SSL_CTX_free(bad_ctx);
    SSL_CTX_free(client_ctx);
    SSL_CTX_free(server_ctx);
    fflush(stderr);
    assert(dup2(old_stderr, STDERR_FILENO) >= 0);
    close(old_stderr);
    fclose(log);
    puts("TLS error handling tests passed");
    return 0;
}
