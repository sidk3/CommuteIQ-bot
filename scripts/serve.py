import asyncio

import uvicorn

from commute.main import create_app

if __name__ == "__main__":
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=8000, access_log=False)
    )
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(server.serve())
