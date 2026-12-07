#!/usr/bin/env python3
"""Discover channel uploads and save comments and coverage in a run folder."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from importlib.metadata import distribution, version
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import requests
from youtube_comment_downloader import YoutubeCommentDownloader
from youtube_comment_downloader.downloader import USER_AGENT

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
CHANNEL_TABS = {"videos", "shorts", "streams", "featured", "playlists", "community", "about"}
ACCESS_ERROR = re.compile(
    r"HTTP Error (?:401|403|429)|rate.limit|too many requests|captcha|"
    r"sign in|consent\.youtube\.com|confirm you.re not a bot", re.I
)


class CollectionError(Exception):
    pass


class TransientError(CollectionError):
    pass


class AccessError(CollectionError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def channel_url(value):
    """Return a canonical Videos tab URL, or None for a plain channel name."""
    value = value.strip()
    if not value:
        raise CollectionError("Enter a channel name, handle or URL.")
    if value.startswith("@"):
        parts = [value]
    elif CHANNEL_ID.fullmatch(value):
        parts = ["channel", value]
    elif re.match(r"^(?:(?:www|m)\.)?youtube\.com(?:/|$)", value, re.I) or "://" in value:
        try:
            url = urlsplit(value if "://" in value else "https://" + value)
        except ValueError as error:
            raise CollectionError("Enter a valid YouTube channel URL.") from error
        if url.scheme not in {"https", "http"} or url.netloc.lower() not in YOUTUBE_HOSTS:
            raise CollectionError("Use a youtube.com channel URL.")
        parts = [unquote(part) for part in url.path.strip("/").split("/")]
        if len(parts) > 1 and parts[-1] in CHANNEL_TABS:
            parts.pop()
    else:
        return None

    if len(parts) == 1 and parts[0].startswith("@"):
        name = parts[0][1:]
    elif len(parts) == 2 and parts[0] in {"channel", "c", "user"}:
        name = parts[1]
        if parts[0] == "channel" and not CHANNEL_ID.fullmatch(name):
            raise CollectionError("The YouTube channel identifier is invalid.")
    else:
        raise CollectionError("Use a channel URL or an @handle.")
    if not name or not any(char.isalnum() for char in name) or not all(
        char.isalnum() or char in "_-." for char in name
    ):
        raise CollectionError("The YouTube handle or channel path is invalid.")
    return "https://www.youtube.com/" + "/".join(quote(part, safe="@") for part in parts) + "/videos"


def retry(operation):
    for attempt in range(3):
        try:
            return operation()
        except TransientError:
            if attempt == 2:
                raise
            time.sleep(2**(attempt + 1))


def list_entries(query, count):
    command = [
        sys.executable, "-X", "utf8", "-m", "yt_dlp", "--ignore-config", "--no-plugin-dirs",
        "--no-cache-dir", "--no-cookies", "--no-cookies-from-browser", "--flat-playlist",
        "--skip-download", "--socket-timeout", "20", "--retries", "0", "--extractor-retries",
        "0", "--playlist-end", str(count), "--dump-single-json", "--", query,
    ]
    try:
        result = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=120)
    except subprocess.TimeoutExpired as error:
        raise TransientError("Video discovery timed out.") from error
    diagnostics = result.stderr.strip()
    if ACCESS_ERROR.search(diagnostics):
        raise AccessError(diagnostics)
    if result.returncode:
        if re.search(r"timed out|HTTP Error 5\d\d|connection (?:reset|refused)|temporary failure", diagnostics, re.I):
            raise TransientError(diagnostics)
        raise CollectionError(diagnostics or "yt-dlp could not read the Videos tab.")
    try:
        playlist = json.loads(result.stdout)
        if not isinstance(playlist, dict) or not isinstance(playlist.get("entries"), list):
            raise ValueError("Playlist entries missing")
    except ValueError as error:
        raise CollectionError("yt-dlp returned an unreadable playlist.") from error
    return playlist, diagnostics


def real_channel_id(value):
    return value if isinstance(value, str) and CHANNEL_ID.fullmatch(value) else None


def resolve_channel(value):
    canonical = channel_url(value)
    if canonical:
        return {"channel_url": canonical}
    results, diagnostics = retry(lambda: list_entries("ytsearch12:" + value.strip(), 12))
    candidates = {}
    for entry in results["entries"]:
        if not isinstance(entry, dict):
            continue
        label = entry.get("channel") or entry.get("uploader")
        identity = real_channel_id(entry.get("channel_id"))
        handle_or_url = entry.get("channel_url") or entry.get("uploader_url") or entry.get("uploader_id")
        if not isinstance(label, str):
            continue
        try:
            address = identity or handle_or_url
            candidate_url = channel_url(address) if isinstance(address, str) else None
        except CollectionError:
            continue
        if candidate_url:
            candidates[candidate_url] = {"name": label, "url": candidate_url}
    exact = [item["url"] for item in candidates.values() if item["name"].casefold() == value.strip().casefold()]
    if len(exact) == 1 and not diagnostics:
        return {"channel_url": exact[0]}
    return {"channel_url": None, "candidates": list(candidates.values()), "diagnostics": diagnostics or None}


class CheckedSession(requests.Session):
    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", (10, 30))
        kwargs["allow_redirects"] = False
        try:
            response = super().request(method, url, **kwargs)
        except (requests.Timeout, requests.ConnectionError) as error:
            raise TransientError(f"YouTube request failed ({type(error).__name__}).") from error
        status = response.status_code
        if status in {401, 403, 429} or 300 <= status < 400:
            wait = response.headers.get("Retry-After")
            suffix = f" Retry-After: {wait}." if wait else ""
            raise AccessError(f"YouTube returned HTTP {status}.{suffix}")
        if status == 408 or status >= 500:
            raise TransientError(f"YouTube returned HTTP {status}.")
        if status != 200:
            raise CollectionError(f"YouTube returned HTTP {status}.")
        if ACCESS_ERROR.search(response.text[:1000]) and "text/html" in response.headers.get("content-type", ""):
            raise AccessError("YouTube returned an access challenge.")
        return response


class CheckedDownloader(YoutubeCommentDownloader):
    """Use upstream parsing while surfacing stalled or failed pagination."""

    def __init__(self, session):
        self.session = session
        self.continuations = set()
        self.saw_comment_page = False

    def ajax_request(self, endpoint, ytcfg, **kwargs):
        token = endpoint["continuationCommand"]["token"]
        if token in self.continuations:
            raise CollectionError("YouTube repeated a continuation token.")
        self.continuations.add(token)
        response = super().ajax_request(endpoint, ytcfg, retries=1, timeout=(10, 30))
        if not response:
            raise CollectionError("YouTube returned an empty comment continuation.")
        if next(self.search_dict(response, "externalErrorMessage"), None):
            return response
        actions = list(self.search_dict(response, "reloadContinuationItemsCommand"))
        actions.extend(self.search_dict(response, "appendContinuationItemsAction"))
        for action in actions:
            target = action.get("targetId", "")
            if target in {"comments-section", "engagement-panel-comments-section"} or target.startswith("comment-replies-item"):
                self.saw_comment_page = True
                return response
        if next(self.search_dict(response, "sortFilterSubMenuRenderer"), None):
            return response
        raise CollectionError("YouTube returned an unrecognised comment continuation.")


def comment_rows(video_id):
    with CheckedSession() as session:
        session.headers["User-Agent"] = USER_AGENT
        downloader = CheckedDownloader(session)
        try:
            yield from downloader.get_comments(video_id, language="en", sleep=0.25)
        except (KeyError, ValueError, TypeError, AttributeError) as error:
            raise CollectionError(f"The downloader could not read YouTube's comment format ({type(error).__name__}).") from error
        except RuntimeError as error:
            if ACCESS_ERROR.search(str(error)):
                raise AccessError(str(error)) from error
            raise CollectionError(str(error)) from error
        except requests.RequestException as error:
            raise CollectionError(f"YouTube request failed ({type(error).__name__}).") from error
        if not downloader.saw_comment_page:
            raise CollectionError("No readable comments section. Comments may be disabled, empty or unavailable.")


def normalize_comment(raw, video):
    comment_id, message = raw.get("cid"), raw.get("text")
    if not isinstance(comment_id, str) or not comment_id or not isinstance(message, str):
        raise CollectionError("The downloader returned a comment without an ID or text.")
    author_id = raw.get("channel") or None
    reply = raw.get("reply")
    parent_id = raw.get("parent_id") or raw.get("parent")
    if not parent_id and reply is True:
        # The pinned downloader identifies replies through YouTube's dotted comment IDs.
        prefix, dot, suffix = comment_id.partition(".")
        parent_id = prefix if prefix and dot and suffix else None
    return {
        "video_id": video["id"], "video_title": video["title"], "comment_id": comment_id,
        "text": message, "author": raw.get("author"), "author_channel_id": author_id,
        "is_creator": (author_id == video["channel_id"]) if author_id and video["channel_id"] else None,
        "likes": raw.get("votes"), "is_reply": reply, "parent_comment_id": parent_id,
        "published": raw.get("time"), "published_timestamp_estimate": raw.get("time_parsed"),
    }


def write_manifest(path, manifest):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def new_run_directory(url):
    root = Path.cwd() / "YouTube Audience Research"
    root.mkdir(exist_ok=True)
    channel = unquote(urlsplit(url).path.split("/")[-2]).removeprefix("@")
    date = datetime.now().strftime("%Y-%m-%d")
    return Path(tempfile.mkdtemp(prefix=f"{channel}-{date}-", dir=root))


def export_comments(run, manifest):
    if manifest.get("status") not in {"complete", "partial", "failed"}:
        raise CollectionError("Finish collection before exporting the comments document.")
    target = run / "comments.md"
    temporary = None
    try:
        with (
            (run / "comments.jsonl").open(encoding="utf-8") as source,
            tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=run,
                                        prefix=".comments-", suffix=".tmp", delete=False) as report,
        ):
            temporary = Path(report.name)
            report.write("# Collected YouTube comments\n\n")
            report.write(f"{manifest['comments']} comments. Collection status is **{manifest['status']}**. "
                         "See [the manifest](manifest.json) for video coverage.\n\n")
            rows = map(json.loads, source)
            number = 0
            for position, video in enumerate(manifest["videos"], 1):
                report.write(f"## Video {position} ({video['comments']} comments)\n\n")
                for line in (video.get("title") or video["id"]).splitlines():
                    report.write(f"    {line}\n")
                report.write("\n")
                for _ in range(video["comments"]):
                    row = next(rows, None)
                    if row is None or row["video_id"] != video["id"]:
                        raise CollectionError("The comments dataset and video counts disagree.")
                    number += 1
                    kind = "reply" if row["is_reply"] else "comment"
                    heading = f"Creator {kind}" if row["is_creator"] is True else kind.capitalize()
                    report.write(f"### {heading} {number}\n\n")
                    for line in row["text"].splitlines() or [""]:
                        report.write(f"    {line}\n")
                    report.write("\n")
            if number != manifest["comments"] or next(rows, None) is not None:
                raise CollectionError("The comments dataset and manifest totals disagree.")
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target


def process_video(video, dataset, digest):
    seen = set()

    def append_comments():
        for raw in comment_rows(video["id"]):
            comment = normalize_comment(raw, video)
            if comment["comment_id"] in seen:
                continue
            line = (json.dumps(comment, ensure_ascii=False) + "\n").encode("utf-8")
            dataset.write(line)
            digest.update(line)
            seen.add(comment["comment_id"])
            video["comments"] += 1
            if comment["is_reply"]:
                video["replies"] += 1

    try:
        retry(append_comments)
        video["status"] = "collected"
    except CollectionError as error:
        video["status"] = "partial" if seen else "failed"
        video["error"] = str(error)
        return isinstance(error, AccessError)
    return False


def collect(url, count, output=None):
    if output is None:
        output = new_run_directory(url)
    else:
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
    manifest_path = output / "manifest.json"
    manifest = {
        "schema": 1, "channel_url": url, "started_utc": utc_now(), "requested_videos": count,
        "ordering": "First entries in the order YouTube returned for the Videos tab",
        "status": "running", "videos": [], "comments": 0, "discovery_issues": [],
    }
    write_manifest(manifest_path, manifest)
    digest = hashlib.sha256()
    try:
        with (output / "comments.jsonl").open("xb") as dataset:
            listing, diagnostics = retry(lambda: list_entries(url, count))
            if diagnostics:
                manifest["discovery_issues"].append(diagnostics)
            root_id = real_channel_id(listing.get("channel_id")) or real_channel_id(listing.get("id"))
            seen_videos = set()
            for item in listing["entries"][:count]:
                video_id = item.get("id") if isinstance(item, dict) else None
                if not isinstance(video_id, str) or not VIDEO_ID.fullmatch(video_id) or video_id in seen_videos:
                    manifest["discovery_issues"].append("An entry had a missing, invalid or duplicate video ID.")
                    continue
                seen_videos.add(video_id)
                manifest["videos"].append({
                    "id": video_id, "title": item.get("title"),
                    "channel_id": real_channel_id(item.get("channel_id")) or root_id,
                    "comments": 0, "replies": 0, "status": "pending",
                })
            if len(seen_videos) < count:
                manifest["discovery_issues"].append(f"Found {len(seen_videos)} distinct Videos-tab entries out of {count} requested.")
            write_manifest(manifest_path, manifest)
            stop = False
            for index, video in enumerate(manifest["videos"]):
                if stop:
                    video.update(status="skipped", error="Stopped after YouTube blocked or redirected a request.")
                else:
                    if index:
                        time.sleep(0.75)
                    stop = process_video(video, dataset, digest)
                dataset.flush()
                manifest["comments"] += video["comments"]
                write_manifest(manifest_path, manifest)
    except (CollectionError, KeyboardInterrupt) as error:
        manifest["discovery_issues"].append(str(error) or "Collection interrupted.")
        for video in manifest["videos"]:
            if video["status"] == "pending":
                video.update(status="partial" if video["comments"] else "skipped", error="Collection interrupted.")
    manifest["comments"] = sum(video["comments"] for video in manifest["videos"])
    incomplete = manifest["discovery_issues"] or any(
        video["status"] != "collected" for video in manifest["videos"]
    )
    manifest["status"] = ("partial" if manifest["comments"] else "failed") if incomplete else "complete"
    manifest["finished_utc"] = utc_now()
    manifest["dataset_sha256"] = digest.hexdigest()
    write_manifest(manifest_path, manifest)
    export_comments(output, manifest)
    return output, manifest


def positive_count(value):
    count = int(value)
    if count < 1:
        raise argparse.ArgumentTypeError("Use a positive video count.")
    return count


def self_check():
    requirements = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8")
    pinned = requirements.splitlines()
    expected_version = pinned[0].split("==", 1)[1]
    direct_download = pinned[1].split(" @ ", 1)[1]
    direct_url, expected_hash = direct_download.split("#", 1)
    actual = json.loads(distribution("youtube-comment-downloader").read_text("direct_url.json") or "{}")
    archive = actual.get("archive_info", {})
    if (
        # PyPI normalises the zero-padded day used in yt-dlp's calendar version.
        tuple(map(int, version("yt-dlp").split("."))) != tuple(map(int, expected_version.split(".")))
        or actual.get("url") != direct_url
        or expected_hash not in {archive.get("hash"), "sha256=" + archive.get("hashes", {}).get("sha256", "")}
        or not hasattr(YoutubeCommentDownloader, "get_comments")
    ):
        raise CollectionError("Installed packages do not match the pinned collector dependencies.")
    print("Collector dependencies verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-check", action="store_true")
    commands = parser.add_subparsers(dest="action")
    resolve = commands.add_parser("resolve", help="Resolve a name, handle or URL to a Videos tab.")
    resolve.add_argument("--channel", required=True)
    fetch = commands.add_parser("collect", help="Write comments and a manifest to a new run directory.")
    fetch.add_argument("--channel", required=True)
    fetch.add_argument("--videos", required=True, type=positive_count)
    fetch.add_argument("--output", type=Path, help="Override the run folder in YouTube Audience Research.")
    export = commands.add_parser("export-comments", help="Create a readable comments document from a saved run.")
    export.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.self_check:
            self_check()
        elif args.action == "resolve":
            print(json.dumps(resolve_channel(args.channel), ensure_ascii=False))
        elif args.action == "collect":
            url = channel_url(args.channel)
            if url is None:
                raise CollectionError("Resolve the channel name first, then collect using its channel URL.")
            output, manifest = collect(url, args.videos, args.output)
            print(json.dumps({"status": manifest["status"], "comments": manifest["comments"],
                              "run_dir": str(output), "manifest": str(output / "manifest.json"),
                              "comments_document": str(output / "comments.md")}, ensure_ascii=False))
            return {"complete": 0, "partial": 3, "failed": 4}[manifest["status"]]
        elif args.action == "export-comments":
            manifest = json.loads((args.run / "manifest.json").read_text(encoding="utf-8"))
            print(export_comments(args.run, manifest))
        else:
            parser.error("Choose resolve, collect, export-comments or --self-check.")
    except (CollectionError, OSError, ValueError, KeyError) as error:
        print(f"Collection error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
