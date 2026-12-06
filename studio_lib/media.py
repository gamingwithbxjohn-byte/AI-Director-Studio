"""Research and ingest media with attribution and explicit shot context."""
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

USER_AGENT = "AI-Director-Studio/0.1 (documentary media research)"
COMMONS = "https://commons.wikimedia.org/w/api.php"
STOCK = {
    "pexels": ("PEXELS_API_KEY", "https://api.pexels.com/v1/search", "https://www.pexels.com/license/"),
    "pixabay": ("PIXABAY_API_KEY", "https://pixabay.com/api/", "https://pixabay.com/service/license-summary/"),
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


def commons(query, limit=8, exact=False):
    params = {
        "action": "query", "format": "json", "formatversion": 2,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
    }
    if exact:
        params["titles"] = query
    else:
        params.update(generator="search", gsrsearch=query, gsrnamespace=6, gsrlimit=limit)
    data = get_json(COMMONS, params)
    results = []
    for page in sorted(data.get("query", {}).get("pages", []), key=lambda item: item.get("index", 0)):
        for info in page.get("imageinfo", []):
            meta = info["extmetadata"]
            data = {key: clean(value.get("value")) for key, value in meta.items()}
            if not info["mime"].startswith(("image/", "video/", "audio/")):
                continue
            results.append({
                "provider": "commons", "title": page["title"], "url": info["url"],
                "source_page": info["descriptionurl"], "author": data.get("Artist"),
                "license": data.get("LicenseShortName"), "license_url": data.get("LicenseUrl"),
                "credit": data.get("Credit"), "restrictions": data.get("Restrictions"),
                "description": data.get("ImageDescription"), "duration_seconds": info.get("duration"),
                "width": info.get("width"), "height": info.get("height"),
            })
    return results


def stock(provider, query):
    name, url, license_url = STOCK[provider]
    key = os.environ.get(name)
    if not key:
        raise ValueError(f"{provider} search requires {name} in the environment")
    if provider == "pexels":
        data = get_json(url, {"query": query, "per_page": 8}, {"Authorization": key}, private=True)
        return [
            {"provider": provider, "title": item["alt"], "url": item["src"]["original"],
             "source_page": item["url"], "author": item["photographer"], "license": "Pexels License",
             "license_url": license_url, "width": item["width"], "height": item["height"]}
            for item in data["photos"]
        ]
    data = get_json(url, {"q": query, "key": key, "per_page": 8}, private=True)
    return [
        {"provider": provider, "title": item["tags"], "url": item["largeImageURL"],
         "source_page": item["pageURL"], "author": item["user"], "license": "Pixabay Content License",
         "license_url": license_url, "width": None, "height": None}
        for item in data["hits"] if item.get("largeImageURL")
    ]


def sha256(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def probe(path, *args):
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", *args, "-show_streams", "-show_format", "-of", "json", str(path)],
        text=True,
    ))


def dimensions(path):
    try:
        with Image.open(path) as image:
            image.verify()
            return image.width, image.height, None
    except Image.UnidentifiedImageError:
        metadata = probe(path)
        streams = metadata["streams"]
        video = next((s for s in streams if s["codec_type"] == "video"), {})
        return video.get("width"), video.get("height"), float(metadata["format"]["duration"])


def allowed(candidate):
    license_name = candidate.get("license", "")
    return (
        license_name in ("Public domain", "CC0", "Pexels License", "Pixabay Content License")
        or bool(re.fullmatch(r"CC BY(?:-SA)? [1-4]\.0", license_name or ""))
    ) and not candidate.get("restrictions")


def select_commons(query):
    words = {word for word in re.findall(r"\w+", query.lower()) if len(word) > 2}
    candidates = []
    for item in commons(query):
        searchable = (item["title"] + " " + (item["description"] or "")).lower()
        hit_count = len(words.intersection(re.findall(r"\w+", searchable)))
        if words and allowed(item) and item["author"] and hit_count >= min(2, len(words)):
            candidates.append((hit_count, item))
    if not candidates:
        raise ValueError("No rights-labeled, relevant Commons candidate; use search to inspect results")
    return max(candidates, key=lambda entry: entry[0])[1]


def download(candidate, output, reason, confirmed=False, expected_sha=None):
    if not reason.strip():
        raise ValueError("Provide the editorial reason this asset matches the shot")
    if not all(candidate.get(key) for key in ("source_page", "author", "license")):
        raise ValueError("Missing source page, author, or license evidence")
    if not allowed(candidate) and not confirmed:
        raise ValueError("Asset needs an explicit rights review and confirmation")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and (not expected_sha or sha256(output) != expected_sha):
        raise ValueError(f"Existing file requires a matching expected checksum: {output}")
    if not output.exists():
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as temporary:
            path = Path(temporary.name)
            try:
                with request(candidate["url"]) as response:
                    if not response.headers.get_content_type().startswith(("image/", "audio/", "video/")):
                        raise ValueError("Source response is not media")
                    remaining = 250 * 1024 * 1024
                    while block := response.read(1024 * 1024):
                        remaining -= len(block)
                        if remaining < 0:
                            raise ValueError("Media exceeds 250 MiB ingest limit")
                        temporary.write(block)
                temporary.flush()
                if expected_sha and sha256(path) != expected_sha:
                    raise ValueError("Downloaded content does not match its pinned checksum")
                dimensions(path)
                path.replace(output)
            finally:
                path.unlink(missing_ok=True)
    width, height, duration = dimensions(output)
    return dict(candidate, path=str(output), width=width, height=height,
                duration_seconds=duration, sha256=sha256(output), shot_match=reason,
                rights_review="editor-confirmed" if confirmed else "provider-metadata")
