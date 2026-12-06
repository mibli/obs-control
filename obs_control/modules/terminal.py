import asyncio
import sys

async def terminal(controller):
    reader = asyncio.StreamReader()
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    try:
        print('Interactive OBS controller. Type help.', flush=True)
        while line := await reader.readline():
            line = line.decode().strip()
            if line == 'quit':
                return
            try:
                result = await controller.command(line)
                if result is not None:
                    print(result, flush=True)
            except Exception as e:
                print(f'Error: {e}', flush=True)
    finally:
        transport.close()

