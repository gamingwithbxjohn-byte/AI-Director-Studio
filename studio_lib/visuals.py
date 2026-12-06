"""Deterministic native-resolution still, cutout, map and drawing components."""
from fractions import Fraction
from functools import lru_cache
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

WIDTH, HEIGHT = 1920, 1080
INK = "#101617"
PAPER = "#f2eade"
MUTED = "#aab1a4"
AMBER = "#f4bd65"
GRID = "#293432"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
SAFE = 74


@lru_cache
def font(size, style):
    names = {"serif": "DejaVuSerif.ttf", "sans": "DejaVuSans.ttf",
             "bold": "DejaVuSans-Bold.ttf", "mono": "DejaVuSansMono.ttf"}
    return ImageFont.truetype(str(FONT_DIR / names[style]), size)


def text(draw, xy, value, size, color=PAPER, style="sans", right=None):
    chosen = font(size, style)
    bbox = draw.textbbox(xy, value, font=chosen, anchor="lt")
    if bbox[0] < SAFE or bbox[1] < SAFE or bbox[2] > (right or WIDTH - SAFE) or bbox[3] > HEIGHT - SAFE:
        raise ValueError(f"Text crosses its safe area at {bbox}: {value!r}")
    draw.text(xy, value, font=chosen, anchor="lt", fill=color)


def ease(value):
    value = max(0, min(1, value))
    return value * value * (3 - 2 * value)


def tone(start, end, weight):
    left = ImageColor.getrgb(start)
    right = ImageColor.getrgb(end)
    return tuple(round(a + (b-a)*weight) for a, b in zip(left, right))


def progress_line(draw, points, color, width, fraction, arrow=False):
    if len(points) < 2 or fraction <= 0:
        return
    remaining = sum(math.dist(a, b) for a, b in zip(points, points[1:])) * min(fraction, 1)
    segment = [tuple(points[0])]
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        if length <= remaining:
            segment.append(tuple(b))
            remaining -= length
        elif length:
            segment.append(tuple(x + (y - x) * remaining / length for x, y in zip(a, b)))
            break
    if len(segment) > 1:
        draw.line(segment, fill=color, width=width, joint="curve")
    if arrow and fraction >= 1:
        (x0, y0), (x, y) = points[-2:]
        angle = math.atan2(y-y0, x-x0)
        tips = [(x - 24*math.cos(angle + sign*0.52), y - 24*math.sin(angle + sign*0.52)) for sign in (-1, 1)]
        draw.polygon([(x, y), *tips], fill=color)


def camera_layer(image, width, height, zoom, dx, dy):
    factor = min(image.width / width, image.height / height) / zoom
    return image.transform(
        (width, height), Image.Transform.AFFINE,
        (factor, 0, (image.width - factor * width) / 2 + dx,
         0, factor, (image.height - factor * height) / 2 + dy),
        resample=Image.Resampling.BICUBIC,
    )


def make_layers(path, outline):
    with Image.open(path) as image:
        prepared = ImageOps.exif_transpose(image).convert("RGB")
    prepared.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    if not outline:
        return prepared, None
    # Inpaint only a narrow neighborhood around the cutout for modest parallax.
    scale = 720 / max(prepared.size)
    small = prepared.resize(tuple(round(side * scale) for side in prepared.size), Image.Resampling.LANCZOS)
    mask = Image.new("L", small.size)
    ImageDraw.Draw(mask).polygon([(x * small.width, y * small.height) for x, y in outline], fill=255)
    initial = np.asarray(mask)
    margin = np.ones((9, 9), dtype=np.uint8)
    outer = cv2.dilate(initial, margin) > 0
    inner = cv2.erode(initial, margin) > 0
    seeds = np.full(initial.shape, cv2.GC_BGD, dtype=np.uint8)
    seeds[outer] = cv2.GC_PR_BGD
    seeds[initial > 0] = cv2.GC_PR_FGD
    seeds[inner] = cv2.GC_FGD
    pixels = np.array(small)
    cv2.setRNGSeed(0)
    cv2.grabCut(pixels, seeds, None, np.zeros((1, 65)), np.zeros((1, 65)), 2, cv2.GC_INIT_WITH_MASK)
    refined = ((seeds == cv2.GC_FGD) | (seeds == cv2.GC_PR_FGD)).astype(np.uint8) * 255
    expanded = cv2.dilate(refined, np.ones((5, 5), dtype=np.uint8))
    removed = Image.fromarray(cv2.inpaint(pixels, expanded, 4, cv2.INPAINT_TELEA))
    removed = removed.resize(prepared.size, Image.Resampling.LANCZOS)
    full_mask = Image.fromarray(refined).resize(prepared.size, Image.Resampling.LANCZOS)
    repaired = Image.composite(removed, prepared, Image.fromarray(expanded).resize(prepared.size))
    foreground = prepared.copy()
    foreground.putalpha(full_mask.filter(ImageFilter.GaussianBlur(1.5)))
    return repaired, foreground


def grid(draw, box, spacing):
    x0, y0, x1, y1 = box
    for x in range(x0, x1 + 1, spacing):
        draw.line((x, y0, x, y1), fill=GRID)
    for y in range(y0, y1 + 1, spacing):
        draw.line((x0, y, x1, y), fill=GRID)


class Scene:
    def __init__(self, spec, media, fps):
        self.spec = spec
        self.fps = fps
        self.layers = None
        self.video = None
        if spec["kind"] in {"photo", "cutout"}:
            path = media[spec["media"]]
            try:
                self.layers = make_layers(path, spec.get("outline"))
            except Image.UnidentifiedImageError:
                if spec.get("outline"):
                    raise ValueError("Animated media requires a separately prepared cutout layer")
                self.video = cv2.VideoCapture(str(path))
                if not self.video.isOpened():
                    raise ValueError(f"Cannot decode B-roll: {path}")
                try:
                    source_fps = self.video.get(cv2.CAP_PROP_FPS)
                    if not math.isfinite(source_fps) or source_fps <= 0:
                        raise ValueError(f"B-roll has no usable frame rate: {path}")
                    self.video_rate = Fraction(str(source_fps)).limit_denominator(1_000_000)
                    self.video_start = Fraction(str(spec.get("media_in_seconds", 0)))
                    if self.video_start < 0:
                        raise ValueError("B-roll in-point must be nonnegative")
                    frame_count = self.video.get(cv2.CAP_PROP_FRAME_COUNT)
                    # A source frame covers the half-open interval until the next one.
                    # Test the final sample against EOF and let decoding enforce unknown lengths.
                    if frame_count > 0 and self.video_frame_at(spec["frames"] - 1) >= int(frame_count):
                        raise ValueError(f"B-roll runs out before the last output sample: {path}")
                except ValueError:
                    self.video.release()
                    raise
                self.last_video_frame = None
                self.last_video_image = None
        self.base = Image.new("RGB", (WIDTH, HEIGHT), INK)
        draw = ImageDraw.Draw(self.base)
        draw.line((110, 100, 1810, 100), fill=GRID, width=2)
        draw.line((110, 958, 1810, 958), fill=GRID, width=2)
        if spec["kind"] in {"diagram", "map"}:
            grid(draw, (840, 170, 1800, 890), 64)
        text(draw, (110, 976), spec.get("footer", "AI DIRECTOR STUDIO"), 19, MUTED, "mono")
        text(draw, (1590, 976), spec.get("section", ""), 19, AMBER, "mono")

    def frame(self, index, samples):
        spec = self.spec
        p = index / max(1, spec["frames"] - 1)
        p_move = ease(p)
        picture = self.base.copy()
        draw = ImageDraw.Draw(picture)
        text(draw, (110, 128), spec["kicker"], 22, AMBER, "mono", 818)
        if self.layers or self.video:
            self.photo(picture, p_move, index)
        if spec["kind"] in {"diagram", "map"}:
            self.drawing(draw, p)
        title = spec["title"]
        title_y = int(263 + (1 - ease(index / 16)) * 18)
        for i, line in enumerate(title):
            text(draw, (110, title_y + i * 100), line, 89, PAPER, "serif", 820)
        body_y = title_y + len(title) * 100 + 58
        draw.line((110, body_y - 27, 170, body_y - 27), fill=AMBER, width=3)
        for i, line in enumerate(spec.get("body", [])):
            text(draw, (110, body_y + i * 38), line, 26, MUTED, "sans", 820)
        self.speech(draw, samples, index)
        transition = spec.get("transition_frames", 0)
        if transition:
            fade = ease(index / transition)
            picture = Image.blend(self.base, picture, fade)
        return picture

    def video_frame_at(self, index):
        return math.floor((self.video_start + Fraction(index, self.fps)) * self.video_rate)

    def photo(self, picture, p, index):
        box = (877, 125, 1810, 917)
        width, height = box[2] - box[0], box[3] - box[1]
        if self.video:
            source_frame = self.video_frame_at(index)
            if self.last_video_frame != source_frame:
                if int(self.video.get(cv2.CAP_PROP_POS_FRAMES)) != source_frame:
                    if not self.video.set(cv2.CAP_PROP_POS_FRAMES, source_frame):
                        raise ValueError(f"Cannot seek to B-roll frame {source_frame}")
                available, source = self.video.read()
                if not available:
                    raise ValueError(f"B-roll ran out at output frame {index}")
                self.last_video_frame = source_frame
                self.last_video_image = Image.fromarray(cv2.cvtColor(source, cv2.COLOR_BGR2RGB))
            bg = self.last_video_image
            fg = None
        else:
            bg, fg = self.layers
        zoom = 1.01 + 0.09 * p
        y = self.spec.get("vertical_framing", 0) * bg.height - p * 0.027 * bg.height
        background = camera_layer(bg, width, height, zoom, -9 + p * 16, y)
        if fg:
            cutout = camera_layer(fg, width, height, zoom, -9 + p * 31, y - p * 4)
            background.paste(cutout, (0, 0), cutout)
        picture.paste(background, box[:2])
        draw = ImageDraw.Draw(picture)
        draw.rectangle(box, outline="#667168", width=1)
        text(draw, (877, 928), self.spec["attribution"], 19, MUTED, "mono")

    def drawing(self, draw, progress):
        for path in self.spec.get("paths", []):
            start, end = path.get("reveal", (0, 1))
            q = ease((progress - start) / (end - start))
            progress_line(draw, path["points"], path.get("color", PAPER), path.get("width", 4), q, path.get("arrow", False))
        for label in self.spec.get("labels", []):
            q = ease((progress - label.get("at", 0)) * 11)
            if q:
                text(draw, label["xy"], label["text"], label.get("size", 23), tone(INK, label.get("color", AMBER), q), "mono")
        for marker in self.spec.get("markers", []):
            if progress >= marker.get("at", 0):
                x, y = marker["xy"]
                draw.ellipse((x-7, y-7, x+7, y+7), fill=AMBER)
        if self.spec.get("attribution"):
            text(draw, (877, 928), self.spec["attribution"], 19, MUTED, "mono")

    def speech(self, draw, samples, index):
        if samples is None:
            return
        for tick in range(32):
            frame = self.spec["start_frame"] + index + tick - 28
            level = samples[frame] if 0 <= frame < len(samples) else 0
            height = 3 + min(30, int(level * 82))
            x = 110 + 8*tick
            draw.line((x, 875 - height, x, 875 + height), fill=AMBER if level > 0.025 else GRID, width=3)
