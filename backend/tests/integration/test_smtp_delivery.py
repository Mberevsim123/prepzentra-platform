"""Verify the SMTP adapter against a local, synthetic SMTP server."""

import socketserver
import threading

from app.integrations.email.sender import send_token


def test_verification_email_reaches_local_smtp(monkeypatch):
    received = []

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b"220 localhost ESMTP\r\n")
            while line := self.rfile.readline():
                command = line.upper().split(None, 1)[0]
                if command in (b"EHLO", b"HELO", b"MAIL", b"RCPT", b"RSET"):
                    self.wfile.write(b"250 OK\r\n")
                elif command == b"DATA":
                    self.wfile.write(b"354 End data\r\n")
                    lines = []
                    while (part := self.rfile.readline()) != b".\r\n":
                        if not part:
                            return
                        lines.append(part)
                    received.append(b"".join(lines))
                    self.wfile.write(b"250 Accepted\r\n")
                elif command == b"QUIT":
                    self.wfile.write(b"221 Bye\r\n")
                    return
                else:
                    self.wfile.write(b"500 Unknown\r\n")

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
        monkeypatch.setenv("SMTP_PORT", str(server.server_address[1]))
        monkeypatch.setenv("SMTP_STARTTLS", "false")
        monkeypatch.setenv("SMTP_USERNAME", "")
        monkeypatch.setenv("SMTP_PASSWORD", "")
        monkeypatch.setenv("MAIL_FROM", "no-reply@example.com")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            send_token("synthetic@example.com", "email verification", "synthetic-token")
            assert len(received) == 1
            assert b"synthetic@example.com" in received[0]
            assert b"synthetic-token" in received[0]
        finally:
            server.shutdown()
            thread.join(timeout=5)
