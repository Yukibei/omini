import asyncio
import sys

import uvicorn


if __name__ == "__main__":
    # Windows 默认 Proactor 循环无法驱动 psycopg 异步检查点。
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    uvicorn.run("omini_review.main:app", host="127.0.0.1", port=8001)
