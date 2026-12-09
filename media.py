"""Reserve existing images' space, defer media, and generate compressed OG thumbnails."""
import copy
import hashlib
import mimetypes
import os
import re
import struct
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup


def _orientation(exif):
    if not exif.startswith(b'Exif\0\0'):
        return 1
    data = exif[6:]
    endian = '<' if data[:2] == b'II' else '>'
    offset = struct.unpack_from(endian + 'I', data, 4)[0]
    count = struct.unpack_from(endian + 'H', data, offset)[0]
    for index in range(count):
        entry = offset + 2 + index * 12
        tag, kind, length = struct.unpack_from(endian + 'HHI', data, entry)
        if tag == 274 and kind == 3 and length == 1:
            return struct.unpack_from(endian + 'H', data, entry + 8)[0]
    return 1


@lru_cache(maxsize=2048)
def image_dimensions(filename):
    """Read headers only; account for rotated JPEGs without an image dependency."""
    try:
        with open(filename, 'rb') as file:
            header = file.read(24)
            if header.startswith(b'\x89PNG\r\n\x1a\n'):
                return struct.unpack('>II', header[16:24])
            if header[:6] in (b'GIF87a', b'GIF89a'):
                return struct.unpack('<HH', header[6:10])
            if header[:4] == b'RIFF' and header[8:12] == b'WEBP':
                file.seek(20)
                payload = file.read(10)
                if header[12:16] == b'VP8X':
                    return (1 + int.from_bytes(payload[4:7], 'little'),
                            1 + int.from_bytes(payload[7:10], 'little'))
                if header[12:16] == b'VP8L' and payload[0] == 0x2f:
                    bits = int.from_bytes(payload[1:5], 'little')
                    return (1 + (bits & 0x3fff), 1 + ((bits >> 14) & 0x3fff))
                if header[12:16] == b'VP8 ' and payload[3:6] == b'\x9d\x01\x2a':
                    return tuple(value & 0x3fff for value in struct.unpack('<HH', payload[6:10]))
            if header[:2] == b'\xff\xd8':
                file.seek(2)
                dimensions, orientation = None, 1
                while True:
                    marker = file.read(1)
                    if not marker:
                        break
                    if marker != b'\xff':
                        continue
                    marker = file.read(1)
                    while marker == b'\xff':
                        marker = file.read(1)
                    if marker in (b'\xda', b'\xd9', b''):
                        break
                    if marker == b'\x00' or marker == b'\x01' or 0xd0 <= marker[0] <= 0xd7:
                        continue
                    length = struct.unpack('>H', file.read(2))[0] - 2
                    if marker == b'\xe1':
                        segment = file.read(length)
                        try:
                            if segment.startswith(b'Exif\0\0'):
                                orientation = _orientation(segment)
                        except (struct.error, IndexError):
                            pass
                    elif marker[0] in (0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7,
                                      0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf):
                        segment = file.read(length)
                        height, width = struct.unpack('>HH', segment[1:5])
                        dimensions = (width, height)
                    else:
                        file.seek(length, 1)
                if dimensions and orientation in (5, 6, 7, 8):
                    dimensions = dimensions[::-1]
                return dimensions
            if filename.lower().endswith('.svg'):
                file.seek(0)
                root = ElementTree.parse(file).getroot()
                viewbox = root.get('viewBox', '').replace(',', ' ').split()
                if len(viewbox) == 4:
                    return tuple(float(value) for value in viewbox[2:])
                return (float(root.get('width', '').removesuffix('px')),
                        float(root.get('height', '').removesuffix('px')))
    except (OSError, ValueError, struct.error, ElementTree.ParseError):
        return None


def ensure_og_thumbnail(static_folder, relative_path, max_dim=1200, max_bytes=250_000):
    """Return a social-card-friendly (rel_path, mime_type, width, height) without altering originals."""
    source_path = os.path.realpath(os.path.join(static_folder, relative_path))
    static_real = os.path.realpath(static_folder)
    if os.path.commonpath([source_path, static_real]) != static_real or not os.path.isfile(source_path):
        return None

    mime = mimetypes.guess_type(relative_path)[0]
    dims = image_dimensions(source_path)
    size = os.path.getsize(source_path)
    ext = Path(relative_path).suffix.lower()

    needs_thumb = (
        ext == '.gif'
        or size > max_bytes
        or (dims is not None and max(dims[0], dims[1]) > max_dim)
    )
    if not needs_thumb:
        return (relative_path, mime or 'image/jpeg', int(dims[0]) if dims else None, int(dims[1]) if dims else None)

    digest = hashlib.sha256(relative_path.encode('utf-8')).hexdigest()[:8]
    stem = re.sub(r'[^a-zA-Z0-9._-]+', '-', Path(relative_path).with_suffix('').as_posix()).strip('-') or 'card'
    og_rel = f'og/{stem}-{digest}.jpg'
    og_path = os.path.join(static_folder, og_rel)

    if os.path.isfile(og_path) and os.path.getmtime(og_path) >= os.path.getmtime(source_path):
        og_dims = image_dimensions(og_path)
        return (og_rel, 'image/jpeg', int(og_dims[0]) if og_dims else None, int(og_dims[1]) if og_dims else None)

    try:
        from PIL import Image, ImageOps
    except ImportError:
        return (relative_path, mime or 'image/jpeg', int(dims[0]) if dims else None, int(dims[1]) if dims else None)

    os.makedirs(os.path.dirname(og_path), exist_ok=True)
    with Image.open(source_path) as im:
        if getattr(im, 'is_animated', False):
            im.seek(0)
        im = ImageOps.exif_transpose(im)
        if im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info):
            rgba = im.convert('RGBA')
            background = Image.new('RGB', rgba.size, (32, 34, 34))
            background.paste(rgba, mask=rgba.split()[3])
            im = background
        elif im.mode != 'RGB':
            im = im.convert('RGB')
        if max(im.size) > max_dim:
            im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        tmp_path = og_path + '.tmp'
        for quality in (82, 75, 68):
            im.save(tmp_path, format='JPEG', quality=quality, optimize=True, progressive=True)
            if os.path.getsize(tmp_path) <= max_bytes:
                break
        os.replace(tmp_path, og_path)
        w, h = im.size
    image_dimensions.cache_clear()
    return (og_rel, 'image/jpeg', int(w), int(h))


def _poster_for_video(static_folder, video_src, base_url):
    source = urlsplit(video_src or '')
    if (source.netloc and source.netloc != urlsplit(base_url).netloc) or not source.path.startswith('/static/'):
        return None
    relative_path = unquote(source.path[len('/static/'):])
    poster_rel = 'posters/' + Path(relative_path).with_suffix('.jpg').as_posix()
    poster_path = os.path.realpath(os.path.join(static_folder, poster_rel))
    static_real = os.path.realpath(static_folder)
    if os.path.commonpath([poster_path, static_real]) == static_real and os.path.isfile(poster_path):
        return '/static/' + poster_rel
    return None


def prepare_media(html, static_folder, base_url):
    first_content_image_seen = False

    def image_or_frame(match):
        nonlocal first_content_image_seen
        tag = BeautifulSoup(match.group(), 'html.parser').find(['img', 'iframe'])
        if tag.name == 'iframe':
            tag.attrs.setdefault('loading', 'lazy')
            return str(tag).split('>', 1)[0] + '>'

        classes = set(tag.get('class', []))
        source = urlsplit(tag.get('src', ''))
        is_logo = source.path == '/static/aklogo.png'
        is_hero = 'hero-photo' in classes
        is_profile = 'profile-pic' in classes
        is_icon = 'rss-icon' in classes

        if is_hero:
            tag['loading'] = 'eager'
            tag.attrs.setdefault('fetchpriority', 'high')
            first_content_image_seen = True
        elif is_logo or is_profile or is_icon:
            tag.attrs.setdefault('loading', 'eager')
        elif not first_content_image_seen and tag.get('loading') != 'lazy':
            tag['loading'] = 'eager'
            tag.attrs.setdefault('fetchpriority', 'high')
            first_content_image_seen = True
        else:
            tag.attrs.setdefault('loading', 'lazy')

        if (not source.netloc or source.netloc == urlsplit(base_url).netloc) and source.path.startswith('/static/'):
            relative_path = unquote(source.path[len('/static/'):])
            filename = os.path.realpath(os.path.join(static_folder, relative_path))
            if os.path.commonpath([filename, os.path.realpath(static_folder)]) == os.path.realpath(static_folder):
                dimensions = image_dimensions(filename)
                if dimensions and all(value > 0 for value in dimensions):
                    width, height = dimensions
                    if not tag.get('width') and not tag.get('height'):
                        tag['width'], tag['height'] = str(int(width)), str(int(height))
                    style = tag.get('style', '')
                    if 'aspect-ratio' not in style:
                        tag['style'] = (style.rstrip('; ') + '; ' if style else '') + f'aspect-ratio: auto {width:g} / {height:g};'
        return str(tag)

    def video(match):
        tag = BeautifulSoup(match.group(), 'html.parser').video
        sources = [tag] + tag.find_all('source')
        first_src = next((source.get('src') for source in sources if source.get('src')), None)
        if not first_src:
            return match.group()
        if not tag.get('poster'):
            poster_url = _poster_for_video(static_folder, first_src, base_url)
            if poster_url:
                tag['poster'] = poster_url
        fallback = copy.deepcopy(tag)
        fallback['preload'] = 'none'
        fallback['controls'] = ''
        fallback.attrs.pop('autoplay', None)
        tag['preload'] = 'none'
        tag['loading'] = 'lazy'
        tag['class'] = tag.get('class', []) + ['deferred-video']
        for source in sources:
            if source.get('src'):
                source['data-src'] = source.attrs.pop('src')
        return str(tag) + '<noscript>' + str(fallback) + '</noscript>'

    # Leave scripts and inline examples untouched. Only serialize the media tags.
    protected = r'(<script\b[^>]*>.*?</script>|<!--.*?-->)'
    chunks = re.split(protected, html, flags=re.IGNORECASE | re.DOTALL)
    start_tag = r'<(?:img|iframe)\b(?:[^>\"\']|\"[^\"]*\"|\'[^\']*\')*>'
    for index in range(0, len(chunks), 2):
        chunks[index] = re.sub(start_tag, image_or_frame, chunks[index], flags=re.IGNORECASE)
        chunks[index] = re.sub(r'<video\b[^>]*>.*?</video>', video, chunks[index],
                               flags=re.IGNORECASE | re.DOTALL)
    return ''.join(chunks)
