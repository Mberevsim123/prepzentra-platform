"""Malware scanning adapters. Production uses ClamAV (clamd INSTREAM); development uses a heuristic scanner."""

from __future__ import annotations

import asyncio
import struct
from dataclasses import dataclass
from typing import Protocol

from app.core.config import settings

EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


@dataclass
class ScanResult:
    clean: bool
    detail: str
    engine: str


class ScanError(Exception):
    pass


class Scanner(Protocol):
    async def scan(self, data: bytes) -> ScanResult: ...


class ClamAVScanner:
    def __init__(self, host: str, port: int, timeout: float = 60.0) -> None:
        self.host, self.port, self.timeout = host, port, timeout

    async def scan(self, data: bytes) -> ScanResult:
        try:
            async with asyncio.timeout(self.timeout):
                reply = await self._instream(data)
        except (OSError, TimeoutError) as exc:
            raise ScanError(f"clamd unavailable: {type(exc).__name__}") from exc
        text = reply.rstrip(b"\0").decode(errors="replace")
        if text.endswith("OK"):
            return ScanResult(True, "no threats found", "clamav")
        if "FOUND" in text:
            return ScanResult(False, text.split(":", 1)[-1].strip()[:200], "clamav")
        raise ScanError(f"unexpected clamd reply: {text[:100]}")

    async def _instream(self, data: bytes) -> bytes:
        reader, writer = await asyncio.open_connection(self.host, self.port)
        try:
            writer.write(b"zINSTREAM\0")
            for i in range(0, len(data), 1 << 16):
                chunk = data[i:i + (1 << 16)]
                writer.write(struct.pack("!L", len(chunk)) + chunk)
                await writer.drain()
            writer.write(struct.pack("!L", 0))
            await writer.drain()
            reply = b""
            while not reply.endswith(b"\0"):
                part = await reader.read(4096)
                if not part:
                    break
                reply += part
            return reply
        finally:
            writer.close()
            await writer.wait_closed()


class HeuristicScanner:
    """Development scanner: detects the EICAR test signature and embedded executables."""

    async def scan(self, data: bytes) -> ScanResult:
        if EICAR in data:
            return ScanResult(False, "Eicar-Test-Signature", "heuristic")
        if b"/EmbeddedFile" in data and (b"MZ\x90\x00" in data or b"\x7fELF" in data):
            return ScanResult(False, "Embedded executable", "heuristic")
        return ScanResult(True, "no threats found", "heuristic")


_scanner: Scanner | None = None


def get_scanner() -> Scanner:
    global _scanner
    if _scanner is None:
        _scanner = ClamAVScanner(settings.CLAMAV_HOST, settings.CLAMAV_PORT) if settings.CLAMAV_HOST else HeuristicScanner()
    return _scanner


def set_scanner(scanner: Scanner | None) -> None:
    global _scanner
    _scanner = scanner
