# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 Verenyx

"""
Helpers for e2e testing: run a real netmuck process with a DB, and talk to it
over TCP.

The general flow is:

    # Start a server
    server = harness.Server()
    server.start()

    # Interact with raw clients using an expect-like interface
    client = server.client()
    client.expect("Welcome to NetMuck!")  # Expect the initial welcome message
    client.send("can I run commands while not logged in?")
    client.expect("Welcome to NetMuck!")  # (No, you can't)

    # Log in as Wizard and run commands
    wiz = server.login()
    output1 = wiz.eval("look")
    output2 = wiz.eval("@pcreate newplayer=password")

    # Log in as another player
    player = server.login("newplayer", "password")

    # Clean up
    server.cleanup()  # or self.addCleanup(server.cleanup) if using unittest
"""

import os
import re
import shutil
import socket
import tempfile
import subprocess
import time
import uuid

# These are baked into base.db. Their bcrypt hashes use cost 4, the minimum
# bcrypt allows, so each login takes ~1ms instead of ~300ms at the server's
# default of 12. Players created by tests (@pcreate) still get cost 12.
WIZARD_USERNAME = "Wizard"
WIZARD_PASSWORD = "potrzebie"

# A second wizard (#2) reserved for Server.stop(), so tests are free to change
# Wizard. Tests should not use or modify it.
TESTHARNESS_USERNAME = "TestHarness"
TESTHARNESS_PASSWORD = "teardown"

HERE = os.path.dirname(os.path.abspath(__file__))  # Path to this file, in the top of e2e
SRC = os.path.dirname(os.path.dirname(HERE))
# Override with NETMUCK=/path/to/netmuck, e.g. to test the ASan build.
NETMUCK = os.environ.get("NETMUCK", os.path.join(SRC, "netmuck"))
FIXTURES = os.path.join(HERE, "fixtures")


class Server:
    def __init__(self, fixture="base.db"):
        """Prepare a netmuck server with a given test fixture. Call start() to
        run it.

        Args:
            fixture: Filename of a DB file in the fixtures/ directory.
        """

        self.fixture = fixture
        self.clients = []
        self.proc = None
        self.asan_reported = False
        self.tempdir = tempfile.mkdtemp(prefix="netmuck-e2e-")

        self.stdout_fh = None
        self.stderr_fh = None

        # Ensure that if any setup step fails, we clean up properly.
        try:
            # Create the directories required by netmuck
            for dir in ["data", "muf", "logs"]:
                os.mkdir(os.path.join(self.tempdir, dir))

            # Copy in the test fixture DB.
            self.db_old_fn = os.path.join(self.tempdir, "data", "db_old.db")
            self.db_new_fn = os.path.join(self.tempdir, "data", "db_new.db")
            shutil.copy(os.path.join(FIXTURES, self.fixture), self.db_old_fn)

            # Generate the other files required for netmuck to operate.
            for name, contents in (
                ("welcome.txt", "Welcome to NetMuck!\n"),
                ("motd.txt", "Message of the Day\n"),
            ):
                with open(os.path.join(self.tempdir, "data", name), "w") as f:
                    f.write(contents)

            # We also need wordlist.txt, which must contain 4096 sorted words for "compression" mode.
            # We'll just use dummy data.
            with open(os.path.join(self.tempdir, "data", "wordlist.txt"), "w") as f:
                for i in range(4096):
                    f.write(f"word{i:04d}\n")

            # We also need files to capture stdout / stderr.
            self.stdout_fh = open(os.path.join(self.tempdir, "stdout.txt"), "ab")
            self.stderr_fh = open(os.path.join(self.tempdir, "stderr.txt"), "ab")
        except BaseException:
            self.cleanup()
            raise

    def _get_free_port(self):
        """Get a free port on localhost, for the server to listen on.

        Returns:
            The port number, as an int.
        """
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def start(self, timeout=5.0):
        """Start the server process and wait for it to be ready.

        Args:
            timeout: Maximum time to wait for the server to accept connections,
            in seconds.

        Returns:
            This Server, so calls can be chained.

        Raises:
            RuntimeError: If the binary is missing, the process exits early, or
                it does not accept connections within the timeout.
        """

        if not os.path.exists(NETMUCK):
            raise RuntimeError(f"Cannot find netmuck binary at {NETMUCK}. Did you build it?")

        # There is a brief race here: the port could theoretically be grabbed
        # by another process between when we get it and when we start the
        # server. This is is unlikely to happen in practice, and the server
        # will fail to start if it does. If it becomes a problem, this can be
        # wrapped with a retry loop.
        self.port = self._get_free_port()
        self.proc = subprocess.Popen(
            [NETMUCK, self.db_old_fn, self.db_new_fn, str(self.port)],
            cwd=self.tempdir,
            stdout=self.stdout_fh,
            stderr=self.stderr_fh,
        )

        # Wait for the server to start answering
        deadline = time.monotonic() + timeout
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"Server process exited with code {self.proc.returncode}\n" + self.logs())
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                return self
            except OSError:
                if time.monotonic() > deadline:
                    self.stop()
                    raise RuntimeError("Server did not start within timeout\n" + self.logs())
                time.sleep(0.05)

    def stop(self, timeout=5.0):
        """Shut the server down cleanly and close all clients.

        Logs in as TestHarness and runs @shutdown, so the server leaves through
        its normal exit path. That is the only path on which LeakSanitizer
        checks for leaks, and it exercises the shutdown code (dump,
        close_sockets, ...) in every test. SIGTERM can't be used for this: it
        goes to bailout()/panic(), which exit without a leak check.

        If the server has already exited (e.g. the test ran @shutdown), only
        the checks below are done.

        Args:
            timeout: Seconds to wait for the server to exit after @shutdown,
            and again after SIGTERM, before killing it.

        Raises:
            AssertionError: If ASan or LeakSanitizer reported an error, or if
                the clean shutdown failed (the server is then killed, so it
                never outlives the test).
        """

        problem = None
        if self.proc and self.proc.poll() is None:  # because it may not have actually started
            try:
                c = self.login(TESTHARNESS_USERNAME, TESTHARNESS_PASSWORD)
                c.send("@shutdown")
                c.expect("Going down - Bye")
                code = self.proc.wait(timeout=timeout)
                if code != 0:
                    problem = f"Server exited with code {code} after @shutdown"
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
                problem = f"Clean shutdown via {TESTHARNESS_USERNAME} failed: {e}"
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
        for c in self.clients:
            c.sock.close()
        self.clients = []

        # With an ASan build, a memory error kills the server and writes a
        # report to stderr, and a clean exit with leaks writes a LeakSanitizer
        # report. Fail here so the report is shown, rather than surfacing later
        # as a timeout or being deleted by cleanup(). Report it only once: the
        # logs persist across restarts and repeated stop() calls. This comes
        # first because a sanitizer report also makes the exit code non-zero.
        logs = self.logs()
        for tool in ("AddressSanitizer", "LeakSanitizer"):
            if f"ERROR: {tool}" in logs and not self.asan_reported:
                self.asan_reported = True
                raise AssertionError(f"{tool} reported an error\n" + logs)
        if problem:
            raise AssertionError(problem + "\n" + logs)

    def restart(self):
        """Restart the server process, loading the database it last saved."""
        self.stop()
        # First check if a new database was dumped.
        if not os.path.exists(self.db_new_fn):
            raise RuntimeError("No new database found to restart from.\n" + self.logs())
        # Move the new database to the old database location before restarting.
        shutil.move(self.db_new_fn, self.db_old_fn)
        self.start()

    def cleanup(self):
        """Clean up the server process and temporary files. This should be called after tests are done."""
        try:
            self.stop()
        finally:
            for fh in (self.stderr_fh, self.stdout_fh):
                if fh:
                    fh.close()
            if self.tempdir and os.path.exists(self.tempdir):
                shutil.rmtree(self.tempdir)

    def client(self):
        """Connect a new client to this server.

        Returns:
            A Client that is connected but not logged in.
        """
        c = Client(self.port)
        self.clients.append(c)
        return c

    def login(self, username=WIZARD_USERNAME, password=WIZARD_PASSWORD):
        """Connect a new client and log it in.

        Args:
            username: Player name to connect as. Defaults to the fixture's wizard.
            password: Password for that player.

        Returns:
            A logged-in Client, positioned just after the message of the day.

        Raises:
            RuntimeError: If the login does not complete.
        """
        c = self.client()
        c.send(f"connect {username} {password}")
        c.expect("Message of the Day")
        return c

    def logs(self):
        """Read the server's captured stdout and stderr.

        Returns:
            Both logs as one string, each under a header.
        """
        ret = []
        for fn in ("stdout.txt", "stderr.txt"):
            try:
                with open(os.path.join(self.tempdir, fn), errors="replace") as f:
                    ret.append(f"--- {fn} ---\n" + f.read())
            except OSError:
                ret.append(f"--- {fn} ---\n<not found>")
        return "\n".join(ret)

    def tf(self):
        """Run an interactive TinyFugue session connected to this server.

        Blocks until you quit TinyFugue (/quit), then returns to the caller.
        Autologin is disabled; use "connect Wizard potrzebie" to log in.

        Raises:
            RuntimeError: If tf is not installed.
        """
        tf_path = shutil.which("tf")
        if tf_path is None:
            raise RuntimeError("tf (TinyFugue) was not found in PATH.")
        subprocess.run([tf_path, "-l", "127.0.0.1", str(self.port)])


class Client:
    """A simple client with an expect-like interface."""

    def __init__(self, port, timeout=1.0):
        """Connect to a server on localhost.

        Args:
            port: TCP port the server is listening on.
            timeout: Connection timeout, in seconds.

        Raises:
            OSError: If the connection cannot be made.
        """
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.buf = b""

    def send(self, line):
        """Send a line to the server, appending a newline.

        Args:
            line: Text to send, encoded as latin-1.
        """
        self.sock.sendall(line.encode("latin-1") + b"\n")

    def send_raw(self, data):
        """Send raw bytes to the server, with no encoding or newline added.

        Args:
            data: The bytes to send.
        """
        self.sock.sendall(data)

    def close(self):
        """Close the connection."""
        self.sock.close()

    def expect(self, pattern, timeout=2.0):
        """Consume received data up through the pattern.

        Data after the match stays buffered for later calls.

        Args:
            pattern: Regular expression to search for in the received data.
            timeout: Maximum time to wait for the pattern, in seconds.

        Returns:
            The match object.

        Raises:
            RuntimeError: If the pattern is not found within the timeout, or
                the connection closes first.
        """

        rx = re.compile(pattern, re.S)
        deadline = time.monotonic() + timeout
        while True:
            m = rx.search(self.buf.decode("latin-1", errors="ignore"))
            if m:
                self.buf = self.buf[m.end() :]
                return m

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break

            try:
                self.sock.settimeout(remaining)
                data = self.sock.recv(4096)
            except socket.timeout:
                break
            if not data:
                raise RuntimeError(f"Connection closed while waiting for pattern {pattern!r}. Buffer: {self.buf!r}")
            self.buf += data

        # Only reachable through break due to timeout
        raise RuntimeError(f"Timeout waiting for pattern {pattern!r}. Buffer: {self.buf!r}")

    def eval(self, line, timeout=2.0):
        """Run one command and return exactly the output it produced.

        The output is wrapped in OUTPUTPREFIX and OUTPUTSUFFIX markers to
        separate the command's output from any other output; other previous
        output will be discarded. This only works for a logged-in client sending
        ordinary commands. Use send() and expect() for anything else, including:
        the login screen, other players' speech, and special commands like QUIT
        and @shutdown, which do not respect the usual output markers.

        Args:
            line: Command to run.
            timeout: Maximum time to wait for the output, in seconds.

        Returns:
            The command's output as sent by the server, without the final
            "\\r\\n". Multi-line output keeps its "\\r\\n" line separators.
            Empty if there was none.

        Raises:
            ValueError: If line is empty or contains a newline. The server
                ignores an empty line entirely (no markers, so this would time
                out), and a newline would send more than one command.
            RuntimeError: As for expect().
        """
        if not line or "\n" in line or "\r" in line:
            raise ValueError(f"eval() needs exactly one non-empty command: {line!r}")
        marker = uuid.uuid4().hex
        begin, end = f"BEGIN-{marker}", f"END-{marker}"
        self.send(f"OUTPUTPREFIX {begin}")
        self.send(f"OUTPUTSUFFIX {end}")
        self.send(line)
        m = self.expect(f"{begin}\r\n(.*?){end}\r\n", timeout=timeout)
        return m.group(1).removesuffix("\r\n")

    def wait_for_close(self, timeout=2.0):
        """Wait for the server to close the connection.

        Args:
            timeout: Maximum time to wait, in seconds.

        Raises:
            RuntimeError: If the connection is still open after the timeout.
        """
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            self.sock.settimeout(remaining)
            try:
                if not self.sock.recv(4096):
                    return
            except socket.timeout:
                break

        # Deadline expired, or recv timed out
        raise RuntimeError("Socket did not close within the timeout.")


# If you just run this file, it will start a server and drop to a python shell so you can experiment.
if __name__ == "__main__":
    server = Server()
    try:
        server.start()
        print(f"Server started successfully on port {server.port}")
        print("Run server.tf() to open a TinyFugue session connected to it.")
        # Then drop to a shell so we can test it a bit
        import code

        code.interact(local=locals())
    finally:
        server.cleanup()
        print("Server stopped.")
