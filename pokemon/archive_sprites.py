"""Read numbered Pokémon sprites from an authenticated archive origin."""
import asyncio
import hashlib
import io
import os
import tempfile
import struct
import zlib
from pathlib import Path

import aiohttp
from PIL import Image
from yarl import URL

MAX_BYTES = 2 * 1024 * 1024


class RenderError(RuntimeError):
    pass


def archive_origin(value):
    """Accept only an HTTPS origin; discard no URL credentials or extra components."""
    try:
        url = URL(value)
        if (url.scheme == "https" and url.host and url.user is None and url.password is None
                and url.raw_path in ("", "/") and not url.query_string and not url.fragment
                and not any(ch.isspace() or ch == chr(92) for ch in value)):
            return str(url.origin())
    except (TypeError, ValueError, UnicodeError):
        pass
    raise RenderError("Enter an HTTPS origin without credentials, a path, query, or fragment.")


def validate_png(data):
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != "PNG" or not (0 < image.width <= 512 and 0 < image.height <= 512):
                raise ValueError()
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, struct.error, zlib.error, Image.DecompressionBombError):
        raise RenderError("The archive returned an invalid sprite PNG.") from None
    return data


def cached_png(path):
    try:
        with path.open("rb") as source:
            data = source.read(MAX_BYTES + 1)
        if 0 < len(data) <= MAX_BYTES:
            return validate_png(data)
    except (OSError, RenderError):
        pass
    return None


def save_png(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as target:
        temp = Path(target.name)
        try:
            target.write(data)
            target.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


class ArchiveSprites:
    def __init__(self, origin, renderer, credentials):
        self.origin = archive_origin(origin)
        key = hashlib.sha256(self.origin.encode()).hexdigest()
        self.service = f"pokemonarchive_{key[:24]}"
        self.cache = renderer.cache_dir
        self.session = renderer._session
        self.prune = renderer._prune
        self.credentials = credentials
        self.slots = asyncio.Semaphore(4)
        self.locks = [asyncio.Lock() for _ in range(32)]

    async def fetch(self, number, back, shiny):
        token = (await self.credentials(self.service)).get("token")
        if not isinstance(token, str) or not token or not token.isascii() or not token.isprintable() or any(c.isspace() for c in token):
            raise RenderError("A valid read-only archive token has not been configured for this origin.")
        params = {"back":str(back).lower(), "shiny":str(shiny).lower()}
        timeout = aiohttp.ClientTimeout(total=7, connect=3)
        async with self.slots:
            session = await self.session()
            try:
                async with session.get(f"{self.origin}/api/v1/sprites/{number}", params=params,
                                       headers={"Authorization":f"Bearer {token}","Accept":"image/png","Accept-Encoding":"identity"},
                                       timeout=timeout, allow_redirects=False, auto_decompress=False) as response:
                    status = response.status
                    if status != 200:
                        reason = {401:"Token missing, expired, or rejected",403:"Access denied",404:"Sprite missing",
                                  503:"Archive unavailable or stored sprite failed verification"}.get(status,"Request failed")
                        if 300 <= status < 400:
                            reason = "Redirect refused"
                        raise RenderError(f"{reason} (HTTP {status}).")
                    if response.content_type != "image/png":
                        raise RenderError("The archive did not return image/png.")
                    if (response.content_length or 0) > MAX_BYTES:
                        raise RenderError("Archive sprite exceeds the size limit.")
                    data = bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        if len(data) + len(chunk) > MAX_BYTES:
                            raise RenderError("Archive sprite exceeds the size limit.")
                        data.extend(chunk)
            except asyncio.TimeoutError:
                raise RenderError("Archive request timed out.") from None
            except aiohttp.ClientError:
                raise RenderError("Could not connect to the archive or read its response.") from None
        return await asyncio.to_thread(validate_png, bytes(data))

    async def get(self, number, *, back=False, shiny=False):
        if not isinstance(number, int) or not 1 <= number <= 1025:
            raise RenderError("Species number is outside the archive catalog.")
        path = self.cache / f"{number}-{'back' if back else 'front'}-{'shiny' if shiny else 'normal'}.png"
        async with self.locks[hash(path) % len(self.locks)]:
            data = await asyncio.to_thread(cached_png, path)
            if data is None:
                data = await self.fetch(number, back, shiny)
                try:
                    await asyncio.to_thread(save_png, path, data)
                    await self.prune()
                except OSError:
                    # The downloaded image is still usable with a read-only or full cache.
                    pass
            return data

    async def probe(self):
        for number in (1, 1025):
            for back in (False, True):
                for shiny in (False, True):
                    try:
                        await self.fetch(number, back, shiny)
                    except RenderError as exc:
                        side = "back" if back else "front"
                        color = "shiny" if shiny else "normal"
                        raise RenderError(f"#{number} {side}/{color}: {exc}") from None
