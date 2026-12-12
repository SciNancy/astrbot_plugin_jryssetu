import random
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from astrbot.api import logger
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .legacy_painter import FortunePainter as LegacyPainter


FONT_DIR = Path(__file__).parent / 'font'


def wrap(text, limit, poetry=False):
    rows = []
    for paragraph in text.splitlines():
        remaining = paragraph.strip()
        while remaining:
            end = min(len(remaining), limit)
            if poetry and len(remaining) > limit:
                target = len(remaining) / ((len(remaining) + limit - 1) // limit)
                breaks = [pos for pos, char in enumerate(remaining[:limit], 1)
                          if char in '，。！？；、' and target * .6 <= pos <= len(remaining) - target * .5]
                end = min(breaks, key=lambda pos: abs(pos - target), default=end)
            while 1 < end < len(remaining) and remaining[end] in '，。！？、：；”）】':
                end -= 1
            rows.append(remaining[:end])
            remaining = remaining[end:]
    return rows


def palette(image):
    sample = image.resize((32, 32), Image.Resampling.BOX)
    channels = [0, 0, 0]
    brightness = area = weight = 0
    for index in range(1024):
        rgb = sample.getpixel((index % 32, index // 32))
        saturation = 1 + max(rgb) - min(rgb)
        for channel, value in enumerate(rgb):
            channels[channel] += value * saturation
        weight += saturation
        importance = 4 if index >= 717 else 1
        brightness += importance * sum(value * factor for value, factor in zip(rgb, (.213, .715, .072)))
        area += importance
    return brightness / area >= 136, [value / weight for value in channels]


def star(draw, center, radius, color):
    points = [(0, -1), (.22, -.25), (.84, 0), (.22, .25), (0, 1), (-.22, .25), (-.84, 0), (-.22, -.25)]
    draw.polygon([(center[0] + dx * radius, center[1] + dy * radius) for dx, dy in points], fill=color)


def blend_edge(canvas, bottom, fade, overlap, paper):
    depth = fade + overlap
    mask = Image.new('L', (1, depth))
    mask.putdata([round(230 * row / fade) if row < fade else round(230 + 25 * (row - fade) / overlap)
                  for row in range(depth)])
    canvas.paste(paper, (0, bottom - depth, canvas.width, bottom), mask.resize((canvas.width, depth)))


class FortunePainter(LegacyPainter):
    def pick(self, user_id, data, now):
        seed = f'{user_id}-{now:%Y-%m-%d}' if self.fixed_daily_fortune else None
        rng = random.Random(seed)
        scores = [key for key in data if key.isdigit() and data[key]]
        groups = ['good' if int(key) > 70 else 'normal' if int(key) >= 56 else 'bad' for key in scores]
        counts = Counter(groups)
        holiday = self.holiday_rates_enabled and now.strftime('%m-%d') in self.holidays
        rates = self.holiday_rates if holiday else self.normal_rates
        defaults = {'good': 40, 'normal': 40, 'bad': 20}
        weights = [rates.get(group, defaults[group]) / counts[group] for group in groups]
        score = rng.choices(scores, weights=weights if sum(weights) > 0 else [1] * len(scores))[0]
        return score, rng.choice(data[score])

    def generate_image_sync(self, user_id, avatar_path, background_path, jrys_data):
        now = datetime.now()
        fallback = jrys_data
        try:
            score, entry = self.pick(user_id, jrys_data, now)
            fallback = {score: [entry]}
            image = self.poster(background_path, avatar_path, score, entry, now)
            with tempfile.NamedTemporaryFile(suffix='.jpg', delete=False) as output:
                try:
                    image.save(output, 'JPEG', quality=91, optimize=True)
                except Exception:
                    output.close()
                    Path(output.name).unlink(missing_ok=True)
                    raise
                return output.name
        except Exception:
            logger.exception('晴签渲染失败，回退到旧版海报')
            return super().generate_image_sync(user_id, avatar_path, background_path, fallback)

    def poster(self, path, avatar_path, score, entry, now):
        with Image.open(path) as source:
            source.draft('RGB', (1800, 1800))
            art = ImageOps.exif_transpose(source).convert('RGB')
        ratio = art.width / art.height
        wide, portrait = ratio > 1.1, ratio < .9
        margin = 0 if wide or portrait else 48
        width = 1800 if wide else 1080
        art_width = width - margin * 2
        art_height = max(1, min(2160, round(art_width / ratio)))
        art = ImageOps.contain(art, (art_width, art_height), Image.Resampling.LANCZOS)
        bright, colors = palette(art)
        light = bright and not portrait
        paper = tuple(round(221 + value * .12 if light else value * .24) for value in colors)
        ink, accent, verse_color = ('#152537', '#ba4228', '#92351f') if light else ('#fffdf5', '#ffdc93', '#ffe2a8')
        title, *tags = entry['fortuneSummary'].split('+')
        verse = wrap(entry['signText'], 24 if wide else 19, True)
        notes = wrap(entry['unsignText'], 38 if wide else 30)
        verse_y = 71 if wide else 308 + (56 if tags else 0)
        note_y = verse_y + len(verse) * 58 + 12
        panel = note_y + len(notes) * 44 + (68 if wide else 104)
        if wide:
            panel = max(panel, 380 if tags else 335)
            overlap = min(150, round(art_height * .14))
        elif portrait:
            overlap = round(art_height * .3)
        else:
            overlap = 0
        top = margin + art_height - overlap
        canvas = Image.new('RGB', (width, top + panel), paper)
        canvas.paste(art, ((width - art.width) // 2, margin))
        if overlap:
            fade = min(220, round(art_height * .16)) if wide else 200
            blend_edge(canvas, art_height, fade, overlap, paper)
        draw = ImageDraw.Draw(canvas)
        if portrait and not bright:
            draw.rounded_rectangle((22, top + 18, width - 22, canvas.height - 18), 52, outline='#7e8491', width=2)

        fonts = {}

        def write(left, baseline, value, size, color=ink, brush=False, anchor='ls'):
            filename = 'MaShanZheng-Regular.ttf' if brush else 'LXGWWenKaiLite-Regular.ttf'
            font_path = FONT_DIR / filename
            if not font_path.is_file():
                font_path = self.font_path
            key = (str(font_path), size)
            if key not in fonts:
                fonts[key] = ImageFont.truetype(*key)
            draw.text((left, top + baseline), value, font=fonts[key], fill=color, anchor=anchor)

        date = now.strftime('%Y / %m / %d')
        if wide:
            draw.line((470, top + 37, 470, canvas.height - 109), fill='#828892', width=2)
            write(72, 58, date, 28)
            star(draw, (409, top + 48), 24, accent)
            write(72, 167, title, min(112, 350 // max(1, len(title))), brush=True)
            write(72, 272, ' · '.join(tags), 27, accent)
        else:
            write(60, 157, title, 130, brush=True)
            write(width - 60, 216, date, 30, anchor='rs')
            draw.line((60, top + 243, width - 60, top + 243), fill='#828892', width=2)
            write(60, 292, ' · '.join(tags), 29, accent)
            orbit = Image.new('RGBA', (260, 200))
            ImageDraw.Draw(orbit).ellipse((14, 57, 246, 143), outline=accent, width=2)
            orbit = orbit.rotate(22, Image.Resampling.BICUBIC)
            canvas.paste(orbit, (width - 303, top - 9), orbit)
            star(draw, (width - 173, top + 91), 56, accent)
            star(draw, (width - 95, top + 39), 16, accent)
        for index in range(7):
            active = index < entry['luckyStar'].count('★')
            star(draw, ((85 if wide else 75) + index * 32, top + 208), 15, accent if active else '#898990')
        write(324 if wide else 298, 219, f'{score} 分', 29)
        for index, line in enumerate(verse):
            write(514 if wide else 60, verse_y + index * 58, line, 48, verse_color, brush=True)
        for index, line in enumerate(notes):
            write(514 if wide else 60, note_y + index * 44, line, 31)
        footer = panel - (48 if wide else 77)
        star(draw, (86, top + footer), 26, accent)
        if avatar_path:
            try:
                with Image.open(avatar_path) as source:
                    avatar = ImageOps.fit(source.convert('RGB'), (56, 56), Image.Resampling.LANCZOS)
                mask = Image.new('L', avatar.size)
                ImageDraw.Draw(mask).ellipse((0, 0, 55, 55), fill=255)
                canvas.paste(avatar, (58, top + footer - 28), mask)
            except OSError:
                logger.warning('头像不可用，保留星标')
        write(129, footer + 10, '今日运势', 28)
        write(width - 60, footer + 9, '仅供娱乐 · 相信科学 · 请勿迷信', 23, anchor='rs')
        return canvas
