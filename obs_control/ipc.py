import asyncio
from contextlib import suppress

async def socket_client(controller, reader, writer):
    try:
        raw = await asyncio.wait_for(reader.readline(), 2)
        if not raw or len(raw) > 4096 or not raw.endswith(b"\n"):
            raise ValueError("Expected one newline-terminated command (max 4096 bytes)")
        line = raw.decode("utf-8").strip()
        if not line or line == "quit":
            raise ValueError("Empty command or terminal-only command")
        result = await controller.command(line)
        response = "OK\n" + (str(result) if result is not None else "")
    except Exception as exc:
        response = "ERR\n" + str(exc)
    try:
        writer.write(response.encode("utf-8") + b"\n")
        await writer.drain()
    except (OSError, ConnectionError):
        pass
    finally:
        writer.close()
        with suppress(OSError):
            await writer.wait_closed()

