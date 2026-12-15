"""Bounded welcome-card composition. No persistent avatar or member-image storage."""
import asyncio
import io
import re
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
import discord
from PIL import Image, ImageDraw, ImageFont, ImageOps

ASSETS = Path(__file__).parent / 'assets'
BACKGROUND_HOSTS = {'sickgaming.net', 'cdn.discordapp.com', 'media.discordapp.net'}
MAX_BYTES = 4 * 1024 * 1024
MAX_PIXELS = 16_000_000
CARD_DEFAULTS = {'background': None, 'position': 'left'}


def validate_background(value):
    value = str(value or '').strip()
    if not value:
        return None
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in BACKGROUND_HOSTS
            or parsed.username or parsed.password or parsed.port not in (None, 443)
            or parsed.fragment or len(value) > 2000):
        raise ValueError('Use an HTTPS image on sickgaming.net, cdn.discordapp.com or media.discordapp.net, or leave blank for the space background.')
    return value


def decode_image(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError('Image size exceeds the card limit.')
    with Image.open(io.BytesIO(raw)) as image:
        if image.format not in {'PNG', 'JPEG', 'WEBP', 'GIF'} or image.width * image.height > MAX_PIXELS:
            raise ValueError('Unsupported or oversized image.')
        image.seek(0)
        return ImageOps.exif_transpose(image).convert('RGB')


def font(size, bold=False):
    return ImageFont.truetype(str(ASSETS / ('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')), size)


def ellipsis(draw, text, face, width):
    text = str(text).replace('\n', ' ')
    if draw.textlength(text, font=face) <= width:
        return text
    while text and draw.textlength(text + '…', font=face) > width:
        text = text[:-1]
    return text + '…'


def wrapped(draw, text, face, width, max_lines=4):
    words = str(text)[:1800].split()
    lines, line = [], ''
    for index, word in enumerate(words):
        candidate = (line + ' ' + word).strip()
        if draw.textlength(candidate, font=face) <= width:
            line = candidate
        else:
            if line:
                lines.append(line)
            if len(lines) == max_lines - 1:
                lines.append(ellipsis(draw, ' '.join(words[index:]), face, width))
                return lines
            line = ellipsis(draw, word, face, width)
    if line and len(lines) < max_lines:
        lines.append(line)
    return lines


def render_card(background, avatars, names, guild_name, message, title='Welcome!', position='left'):
    image = ImageOps.fit(decode_image(background or (ASSETS / 'space.jpg').read_bytes()), (1080, 420)).convert('RGBA')
    image = Image.alpha_composite(image, Image.new('RGBA', image.size, (8, 10, 24, 125)))
    panel = Image.new('RGBA', image.size, (0, 0, 0, 0))
    ImageDraw.Draw(panel).rounded_rectangle((22, 22, 1058, 398), radius=28, fill=(13, 16, 37, 165), outline=(159, 144, 240, 210), width=2)
    image = Image.alpha_composite(image, panel)
    draw = ImageDraw.Draw(image)
    avatar_x = 70 if position == 'left' else 790
    text_x = 350 if position == 'left' else 62
    width = 660
    count = len(names)
    shown = min(count, 3)
    for index in range(shown):
        size = 220 if shown == 1 else 110
        x = avatar_x if shown == 1 else avatar_x + (index % 2) * 114
        y = 100 if shown == 1 else 90 + (index // 2) * 114
        try:
            avatar = ImageOps.fit(decode_image(avatars[index]), (size, size))
        except (ValueError, OSError, IndexError):
            avatar = Image.new('RGB', (size, size), '#534780')
            placeholder = ImageDraw.Draw(avatar)
            face = font(size//3, True)
            initial = (names[index][:1] or '?').upper()
            box = placeholder.textbbox((0, 0), initial, font=face)
            placeholder.text(((size-(box[2]-box[0]))/2, (size-(box[3]-box[1]))/2-box[1]), initial, font=face, fill='white')
        mask = Image.new('L', (size, size)); ImageDraw.Draw(mask).ellipse((0, 0, size-1, size-1), fill=255)
        draw.ellipse((x-4, y-4, x+size+3, y+size+3), fill='#beb0ff')
        image.paste(avatar, (x, y), mask)
    draw.text((text_x, 59), ellipsis(draw, guild_name.upper(), font(20, True), width), font=font(20, True), fill='#c6baff')
    draw.text((text_x, 95), ellipsis(draw, title or 'Welcome!', font(34, True), width), font=font(34, True), fill='white')
    name = names[0] if count == 1 else f'{count} new members'
    draw.text((text_x, 146), ellipsis(draw, name, font(28), width), font=font(28), fill='#e7e0ff')
    for index, line in enumerate(wrapped(draw, message, font(24), width, 4)):
        draw.text((text_x, 207+index*33), line, font=font(24), fill='#f0f1f9')
    output = io.BytesIO(); image.convert('RGB').save(output, format='PNG', optimize=True); output.seek(0)
    return output


class CardRenderer:
    def __init__(self):
        self.semaphore = asyncio.Semaphore(2)
        self.cache = OrderedDict()

    async def background(self, url):
        if not url:
            return None
        url = validate_background(url)
        cached = self.cache.get(url)
        if cached and time.monotonic()-cached[0] < 3600:
            self.cache.move_to_end(url)
            return cached[1]
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
            async with session.get(url, allow_redirects=False) as response:
                if response.status != 200 or response.headers.get('Content-Type', '').split(';')[0] not in {'image/png','image/jpeg','image/webp','image/gif'}:
                    raise ValueError('The background did not return an image.')
                raw = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES:
                        raise ValueError('Background is too large.')
        decoded = await asyncio.to_thread(decode_image, bytes(raw))
        decoded.close()
        self.cache[url] = (time.monotonic(), bytes(raw))
        while len(self.cache) > 8:
            self.cache.popitem(last=False)
        return bytes(raw)

    async def compose(self, members, guild_name, message, title, settings, *, names=None):
        async with self.semaphore:
            fallback = False
            try:
                background = await self.background(settings.get('background'))
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, OSError):
                background = None
                fallback = True
            avatars = []
            for member in members[:3]:
                try:
                    asset = member.display_avatar.with_size(256).with_static_format('png')
                    avatars.append(await asyncio.wait_for(asset.read(), timeout=3))
                except (AttributeError, aiohttp.ClientError, asyncio.TimeoutError, OSError, discord.HTTPException):
                    avatars.append(None)
            names = names if names is not None else [getattr(member, 'display_name', str(member)) for member in members]
            output = await asyncio.to_thread(render_card, background, avatars, names, guild_name,
                                             message, title, settings.get('position', 'left'))
            output.welcome_background_fallback = fallback
            return output
