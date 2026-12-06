"""Research and ingest media with attribution and explicit shot context."""
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

USER_AGENT = "AI-Director-Studio/0.1 (documentary media research)"
COMMONS = "https://commons.wikimedia.org/w/api.php"
STOCK = {
    "pexels": ("PEXELS_API_KEY", "https://api.pexels.com/v1/search",
               "https://api.pexels.com/v1/videos/search", "https://www.pexels.com/license/"),
    "pixabay": ("PIXABAY_API_KEY", "https://pixabay.com/api/",
                "https://pixabay.com/api/videos/", "https://pixabay.com/service/license-summary/"),
}


def clean(value):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).split())


class RejectRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"Stock API redirected with HTTP {code}; review its endpoint")


def request(url, params=None, headers=None, private=False):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.username or not parsed.hostname:
        raise ValueError("Media requests require an HTTPS URL without embedded credentials")
    suffix = "?" + urllib.parse.urlencode(params) if params else ""
    req = urllib.request.Request(url + suffix, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        opener = urllib.request.build_opener(RejectRedirects()) if private else urllib.request.build_opener()
        response = opener.open(req, timeout=30)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"HTTP {exc.code} from {urllib.parse.urlsplit(exc.url).hostname}") from None
    except urllib.error.URLError:
        raise ValueError(f"Could not connect to {parsed.hostname} or its provider redirect") from None
    return response


def get_json(url, params, headers=None, private=False):
    with request(url, params, headers, private) as response:
        return json.load(response)


def commons(query, limit=8, exact=False, kind=None):
    params = {
        "action": "query", "format": "json", "formatversion": 2,
        "prop": "imageinfo", "iiprop": "url|size|mime|mediatype|extmetadata",
    }
    if exact:
        params["titles"] = query
    else:
        search = f"{query} filetype:{kind}" if kind else query
        params.update(generator="search", gsrsearch=search, gsrnamespace=6, gsrlimit=limit)
    data = get_json(COMMONS, params)
    results = []
    for page in sorted(data.get("query", {}).get("pages", []), key=lambda item: item.get("index", 0)):
        for info in page.get("imageinfo", []):
            mime = info["mime"]
            actual_kind = {"VIDEO": "video", "AUDIO": "audio"}.get(
                info.get("mediatype"), mime.partition("/")[0])
            if actual_kind not in ("image", "video", "audio") or (kind and kind != actual_kind):
                continue
            meta = {key: clean(value.get("value")) for key, value in info.get("extmetadata", {}).items()}
            results.append({
                "provider": "commons", "title": page["title"], "url": info["url"],
                "kind": actual_kind, "mime_type": mime,
                "source_page": info["descriptionurl"], "author": meta.get("Artist"),
                "license": meta.get("LicenseShortName"), "license_url": meta.get("LicenseUrl"),
                "credit": meta.get("Credit"), "restrictions": meta.get("Restrictions"),
                "description": meta.get("ImageDescription"), "duration_seconds": info.get("duration"),
                "width": info.get("width"), "height": info.get("height"),
            })
    return results


def stock(provider, query, kind="image"):
    name, photo_url, video_url, license_url = STOCK[provider]
    key = os.environ.get(name)
    if not key:
        raise ValueError(f"{provider} {kind} search requires {name} in the environment")
    url = video_url if kind == "video" else photo_url
    if provider == "pexels":
        data = get_json(url, {"query": query, "per_page": 8}, {"Authorization": key}, private=True)
        if kind == "video":
            return stock_videos(provider, data["videos"], license_url)
        return [
            {"provider": provider, "kind": kind, "title": item["alt"], "url": item["src"]["original"],
             "source_page": item["url"], "author": item["photographer"], "license": "Pexels License",
             "license_url": license_url, "width": item["width"], "height": item["height"]}
            for item in data["photos"]
        ]
    data = get_json(url, {"q": query, "key": key, "per_page": 8}, private=True)
    if kind == "video":
        return stock_videos(provider, data["hits"], license_url)
    return [
        {"provider": provider, "kind": kind, "title": item["tags"], "url": item["largeImageURL"],
         "source_page": item["pageURL"], "author": item["user"], "license": "Pixabay Content License",
         "license_url": license_url, "width": None, "height": None}
        for item in data["hits"] if item.get("largeImageURL")
    ]


def stock_videos(provider, entries, license_url):
    # Prefer the highest resolution within Full HD, or the smallest rendition above it.
    def resolution(entry):
        _, file = entry
        short, long = sorted((file["width"], file["height"]))
        fits = short <= 1080 and long <= 1920
        pixels = short * long
        return fits, pixels if fits else -pixels

    results = []
    for item in entries:
        if provider == "pexels":
            source_page = item["url"]
            slug = urllib.parse.unquote(urllib.parse.urlsplit(source_page).path.rstrip("/").split("/")[-1])
            title = slug.removesuffix(f"-{item['id']}").replace("-", " ") or f"Pexels video {item['id']}"
            author = item["user"]["name"]
            license_name = "Pexels License"
            files = [(file.get("link"), file) for file in item["video_files"] if file.get("file_type") == "video/mp4"]
        else:
            source_page, title, author = item["pageURL"], item["tags"], item["user"]
            license_name = "Pixabay Content License"
            files = [(file.get("url"), file) for file in item["videos"].values()]
        files = [(url, file) for url, file in files
                 if url and url.startswith("https://") and file.get("width") and file.get("height")]
        if not files:
            continue
        url, file = max(files, key=resolution)
        results.append({
            "provider": provider, "kind": "video", "mime_type": "video/mp4", "title": title, "url": url,
            "source_page": source_page, "author": author, "license": license_name, "license_url": license_url,
            "duration_seconds": item.get("duration"), "width": file["width"], "height": file["height"],
        })
    return results


def sha256(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def probe(path, *args, timeout=None):
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", *args, "-show_streams", "-show_format", "-of", "json", str(path)],
        text=True, timeout=timeout,
    ))


def inspect_media(path, expected_kind):
    if expected_kind not in ("video", "audio"):
        try:
            with Image.open(path) as image:
                image.verify()
                return "image", image.width, image.height, None
        except Image.UnidentifiedImageError:
            if expected_kind == "image":
                raise ValueError("Downloaded file is not a supported image") from None
    metadata = probe(path, "-protocol_whitelist", "file,pipe", timeout=30)
    streams = metadata["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), {})
    kind = "video" if video else "audio" if any(s["codec_type"] == "audio" for s in streams) else None
    if not kind or (expected_kind and expected_kind != kind):
        raise ValueError(f"Expected {expected_kind or 'media'} but found {kind or 'no playable stream'}")
    duration = video.get("duration") or metadata["format"].get("duration")
    if duration in (None, "N/A"):
        duration = metadata["format"].get("duration")
    if duration in (None, "N/A") or float(duration) <= 0:
        raise ValueError("Downloaded media has no positive duration")
    return kind, video.get("width"), video.get("height"), float(duration)


def allowed(candidate):
    license_name = candidate.get("license", "")
    return (
        license_name in ("Public domain", "CC0", "Pexels License", "Pixabay Content License")
        or bool(re.fullmatch(r"CC BY(?:-SA)? [1-4]\.0", license_name or ""))
    ) and not candidate.get("restrictions")


def select_commons(query, kind="image"):
    words = {word for word in re.findall(r"\w+", query.lower()) if len(word) > 2}
    candidates = []
    for item in commons(query, kind=kind):
        searchable = (item["title"] + " " + (item["description"] or "")).lower()
        hit_count = len(words.intersection(re.findall(r"\w+", searchable)))
        if words and allowed(item) and item["author"] and hit_count >= min(2, len(words)):
            candidates.append((hit_count, item))
    if not candidates:
        raise ValueError("No rights-labeled, relevant Commons candidate; use search to inspect results")
    return max(candidates, key=lambda entry: entry[0])[1]


def download(candidate, output, reason, confirmed=False, expected_sha=None, kind=None):
    if not reason.strip():
        raise ValueError("Provide the editorial reason this asset matches the shot")
    if not all(candidate.get(key) for key in ("source_page", "author", "license")):
        raise ValueError("Missing source page, author, or license evidence")
    if not allowed(candidate) and not confirmed:
        raise ValueError("Asset needs an explicit rights review and confirmation")
    declared_kind = candidate.get("kind")
    if kind and declared_kind and kind != declared_kind:
        raise ValueError(f"Selected candidate is {declared_kind}, expected {kind}")
    expected_kind = kind or declared_kind
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and (not expected_sha or sha256(output) != expected_sha):
        raise ValueError(f"Existing file requires a matching expected checksum: {output}")
    if output.exists():
        actual_kind, width, height, duration = inspect_media(output, expected_kind)
    else:
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as temporary:
            path = Path(temporary.name)
            try:
                with request(candidate["url"]) as response:
                    content_type = response.headers.get_content_type()
                    if not content_type.startswith(("image/", "audio/", "video/")) and content_type not in (
                        "application/ogg", "application/mp4", "application/octet-stream",
                    ):
                        raise ValueError("Source response is not media")
                    remaining = 250 * 1024 * 1024
                    deadline = time.monotonic() + 90
                    while block := response.read1(1024 * 1024):
                        if time.monotonic() >= deadline:
                            raise ValueError("Media download exceeded its time limit")
                        remaining -= len(block)
                        if remaining < 0:
                            raise ValueError("Media exceeds 250 MiB ingest limit")
                        temporary.write(block)
                temporary.flush()
                if expected_sha and sha256(path) != expected_sha:
                    raise ValueError("Downloaded content does not match its pinned checksum")
                actual_kind, width, height, duration = inspect_media(path, expected_kind)
                path.replace(output)
            finally:
                path.unlink(missing_ok=True)
    return dict(candidate, path=str(output), kind=actual_kind, width=width, height=height,
                duration_seconds=duration, sha256=sha256(output), shot_match=reason,
                rights_review="editor-confirmed" if confirmed else "provider-metadata")
