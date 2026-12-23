"""Client-side recording sources. Never pass an object URL or its credentials to the ASR host."""

from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import httpx


@asynccontextmanager
async def recording(value, remote):
    if "://" not in value:
        source = Path(value).resolve(strict=True)
        if not source.is_file():
            raise ValueError("Expected a regular audio or video file.")
        yield source
        return
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username is not None:
        raise ValueError("Use an HTTPS object URL without embedded user credentials.")
    limit = (await remote.request("GET", "limits")).json()["file_bytes"]
    with TemporaryDirectory() as temp:
        path = Path(temp) / ("object" + Path(url.path).suffix)
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=90) as client:
                async with client.stream("GET", value) as response:
                    response.raise_for_status()
                    with path.open("xb") as target:
                        async for block in response.aiter_bytes(1024**2):
                            if target.tell() + len(block) > limit:
                                raise ValueError("Object exceeds the server's recording limit.")
                            target.write(block)
        except httpx.HTTPError:
            raise ValueError("Object download failed. Check HTTPS access and expiry.") from None
        yield path
