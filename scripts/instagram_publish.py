from __future__ import annotations

import argparse
import subprocess
import json
import os
import time
import re
from io import BytesIO
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
AGENDA = ROOT / "automation" / "agenda.json"
POSTS = ROOT / "automation" / "posts.json"
# Token de usuário do sistema: usar a Graph API da Meta.
API = "https://graph.facebook.com/v23.0"


def load(path, fallback):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else fallback


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def request(method, path, token, data=None):
    url = f"{API}/{path.lstrip('/')}"
    headers = {"Authorization": f"Bearer {token}"}
    body = None
    if method == "GET":
        if data:
            url += "?" + urlencode(data)
    else:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urlencode(data or {}).encode()
    with urlopen(Request(url, data=body, headers=headers, method=method), timeout=60) as response:
        return json.loads(response.read().decode())


def post_type(post):
    if post.get("media_type") == "reel" or post.get("video_url"):
        return "reel"
    return "carousel"


def relative_luminance(rgb):
    values = np.asarray(rgb, dtype=np.float32) / 255.0
    linear = np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)
    return float(linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722)


def validate_image_bytes(data, label):
    try:
        with Image.open(BytesIO(data)) as source:
            if source.format not in {"PNG", "JPEG"}:
                raise RuntimeError(f"Unsupported carousel image format: {source.format}")
            image = np.asarray(source.convert("RGB"))
    except Exception as exc:
        raise RuntimeError(f"Carousel image cannot be decoded: {label} ({exc})") from exc

    height, width, _ = image.shape
    if (width, height) != (1080, 1350):
        raise RuntimeError(f"Carousel image must be 1080x1350: {label} ({width}x{height})")

    # Compare visible foreground edges with the dominant corner background. This
    # catches dark text rendered on the navy template before Instagram can publish it.
    corners = np.concatenate((
        image[:40, :40].reshape(-1, 3), image[:40, -40:].reshape(-1, 3),
        image[-40:, :40].reshape(-1, 3), image[-40:, -40:].reshape(-1, 3),
    ))
    background = np.median(corners, axis=0)
    background_luminance = relative_luminance(background)
    if background_luminance < 0.08:
        crop = image[int(height * 0.12):int(height * 0.88), int(width * 0.04):int(width * 0.96)].astype(np.int16)
        horizontal = np.max(np.abs(crop[:-1, 1:] - crop[:-1, :-1]), axis=2)
        vertical = np.max(np.abs(crop[1:, :-1] - crop[:-1, :-1]), axis=2)
        edge = np.maximum(horizontal, vertical)
        changed = np.max(np.abs(crop[:-1, :-1] - background), axis=2) > 28
        visible_edges = (edge >= 20) & changed
        edge_count = int(visible_edges.sum())
        if edge_count >= 1000:
            pixels = crop[:-1, :-1].astype(np.float32) / 255.0
            linear = np.where(pixels <= 0.04045, pixels / 12.92, ((pixels + 0.055) / 1.055) ** 2.4)
            luminance = linear[:, :, 0] * 0.2126 + linear[:, :, 1] * 0.7152 + linear[:, :, 2] * 0.0722
            contrast = (np.maximum(luminance, background_luminance) + 0.05) / (np.minimum(luminance, background_luminance) + 0.05)
            low_contrast = int((visible_edges & (contrast < 2.0)).sum())
            if low_contrast / edge_count > 0.35:
                raise RuntimeError(f"Carousel slide has low-contrast text on a dark background: {label}")


def validate_post(post):
    if not isinstance(post.get("caption"), str) or not post["caption"].strip():
        raise RuntimeError("Post caption is missing")

    if post_type(post) == "reel":
        video_url = post.get("video_url")
        if not isinstance(video_url, str) or not video_url.startswith("https://"):
            raise RuntimeError("Reel video_url must use a public HTTPS URL")
        return

    images = post.get("images", [])
    if not 2 <= len(images) <= 10:
        raise RuntimeError("Carousel must contain between 2 and 10 images")
    if not all(isinstance(image, str) and image.startswith("https://") for image in images):
        raise RuntimeError("Every carousel image must use a public HTTPS URL")
    names = [image.split("?", 1)[0].rsplit("/", 1)[-1] for image in images]
    numbers = []
    for name in names:
        match = re.search(r"(?:slide[-_]?|carrossel[-_]?)(\d+)", name, re.I)
        if not match:
            raise RuntimeError(f"Image filename has no slide number: {name}")
        numbers.append(int(match.group(1)))
    if numbers != list(range(1, len(images) + 1)):
        raise RuntimeError(f"Carousel images must be ordered 01..{len(images)}; got {numbers}")
    for image in images:
        try:
            with urlopen(Request(image, headers={"User-Agent": "EB-Instagram-Automation/1.0"}), timeout=30) as response:
                content_type = response.headers.get("Content-Type", "")
                if response.status != 200 or "image/" not in content_type:
                    raise RuntimeError(f"Image is not public PNG/JPEG: {image}")
                data = response.read(20 * 1024 * 1024 + 1)
                if len(data) > 20 * 1024 * 1024:
                    raise RuntimeError(f"Carousel image exceeds 20 MB: {image}")
            validate_image_bytes(data, image)
        except Exception as exc:
            raise RuntimeError(f"Image preflight failed: {image} ({exc})") from exc

def find(post_id):
    for post in load(POSTS, []):
        if str(post["id"]) == str(post_id):
            validate_post(post)
            return post
    raise RuntimeError("Post not found")


def wait_for_container(container_id, token):
    for _ in range(36):
        status = request("GET", container_id, token, {"fields": "status_code,status"})
        if status.get("status_code") == "FINISHED":
            return
        if status.get("status_code") == "ERROR":
            raise RuntimeError(str(status))
        time.sleep(5)
    raise RuntimeError("Instagram processing timeout")


def publish_carousel(post, token, user):
    children = []
    for image in post["images"]:
        child = request("POST", f"{user}/media", token, {"image_url": image, "is_carousel_item": "true"})
        children.append(child["id"])
    container = request(
        "POST",
        f"{user}/media",
        token,
        {"media_type": "CAROUSEL", "children": ",".join(children), "caption": post["caption"]},
    )["id"]
    wait_for_container(container, token)
    return request("POST", f"{user}/media_publish", token, {"creation_id": container})["id"]


def publish_reel(post, token, user):
    container = request(
        "POST",
        f"{user}/media",
        token,
        {
            "media_type": "REELS",
            "video_url": post["video_url"],
            "caption": post["caption"],
            "share_to_feed": "true",
        },
    )["id"]
    wait_for_container(container, token)
    return request("POST", f"{user}/media_publish", token, {"creation_id": container})["id"]


def publish(post_id):
    token = os.getenv("IG_TOKEN")
    user = os.getenv("IG_USER_ID")
    if not token or not user:
        raise RuntimeError("IG secrets not configured")
    post = find(post_id)
    if post_type(post) == "reel":
        return publish_reel(post, token, user)
    return publish_carousel(post, token, user)


def asutc(value):
    date = datetime.fromisoformat(value)
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone(timedelta(hours=-3)))
    return date.astimezone(timezone.utc)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--operation", required=True, choices=("agendar", "verificar", "diagnosticar", "processar", "aguardar"))
    parser.add_argument("--post-id", default="")
    parser.add_argument("--scheduled-at", default="")
    args = parser.parse_args()
    agenda = load(AGENDA, None)
    if not isinstance(agenda, list) or len({str(i["post_id"]) for i in agenda}) != len(agenda):
        raise RuntimeError("Agenda ausente, invalida ou com IDs repetidos")
    if args.post_id and not re.fullmatch(r"[1-9][0-9]*", args.post_id):
        raise RuntimeError("ID invalido")
    existing = next((i for i in agenda if str(i["post_id"]) == args.post_id), None)
    if args.operation == "agendar" and existing is not None:
        if existing.get("status") != "agendado" or existing.get("media_id"):
            raise RuntimeError("Post bloqueado: " + str(existing.get("status")))

    if args.operation == "agendar":
        if not args.post_id or not args.scheduled_at:
            raise RuntimeError("post_id and scheduled_at required")
        find(args.post_id)
        scheduled_at = asutc(args.scheduled_at)
        if scheduled_at <= datetime.now(timezone.utc):
            raise RuntimeError("Scheduled time must be in the future")
        agenda = [item for item in agenda if str(item["post_id"]) != args.post_id]
        agenda.append({"post_id": int(args.post_id), "scheduled_at": scheduled_at.isoformat(), "status": "agendado"})
        save(AGENDA, agenda)
        print("AGENDADO", args.post_id)
        return

    if args.operation == "aguardar":
        print("AGUARDANDO", args.post_id)
        return

    if args.operation == "diagnosticar":
        token = os.getenv("IG_TOKEN")
        user = os.getenv("IG_USER_ID")
        if not token or not user:
            raise RuntimeError("IG secrets not configured")
        profile = request("GET", user, token, {"fields": "id,username"})
        print("INSTAGRAM_PROFILE", profile.get("id", ""), profile.get("username", ""))
        return

    if args.operation == "verificar":
        token = os.getenv("IG_TOKEN")
        user = os.getenv("IG_USER_ID")
        if not token or not user:
            raise RuntimeError("IG secrets not configured")
        profile = request("GET", user, token, {"fields": "id,username"})
        if str(profile.get("id")) != str(user):
            raise RuntimeError("Instagram user mismatch")
        print("INSTAGRAM_OK", profile.get("username", ""))
        return

    now = datetime.now(timezone.utc)
    due = sorted((i for i in agenda if i.get("status") == "agendado"
                  and asutc(i["scheduled_at"]) <= now), key=lambda i: asutc(i["scheduled_at"]))
    if not due:
        print("SEM_PUBLICACOES_PENDENTES")
        return
    existing = due[0]
    if now - asutc(existing["scheduled_at"]) > timedelta(hours=1):
        for item in due:
            if now - asutc(item["scheduled_at"]) > timedelta(hours=1):
                item["status"] = "revisar_atraso"
        save(AGENDA, agenda)
        raise RuntimeError("Atraso superior a uma hora. Revisar agenda.")

    if existing.get("media_id"):
        raise RuntimeError("Post ja possui media_id")
    pid = existing["post_id"]
    if not os.getenv("IG_TOKEN") or not os.getenv("IG_USER_ID"):
        raise RuntimeError("IG secrets not configured")
    existing.update(status="publicando", last_attempt_at=now.isoformat())
    save(AGENDA, agenda)
    if os.getenv("GITHUB_ACTIONS") == "true":
        # Record the reservation remotely before any Instagram write.
        for command in (["add", "automation/agenda.json"],
                        ["commit", "-m", f"Reserva publicacao {pid}"],
                        ["push", "origin", "HEAD:main"]):
            subprocess.run(["git", *command], cwd=ROOT, check=True)
    try:
        media_id = publish(pid)
        if not media_id:
            raise RuntimeError("Instagram sem media_id")
    except Exception as exc:
        existing.update(status="revisar", last_error=type(exc).__name__)
        save(AGENDA, agenda)
        raise
    existing.update(status="publicado", published_at=datetime.now(timezone.utc).isoformat(), media_id=media_id)
    for key in ("attempts", "last_error", "last_attempt_at"):
        existing.pop(key, None)
    save(AGENDA, agenda)
    print("PUBLICADO", pid, media_id)


if __name__ == "__main__":
    main()
