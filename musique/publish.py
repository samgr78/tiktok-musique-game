"""Publication programmée sur YouTube Shorts via l'API Zernio.

File d'attente : une vidéo par jour à PUBLISH_TIME (18:00 par défaut), en
partant du premier jour libre. Le fichier output/queue.json garde la trace
de ce qui est déjà programmé : relancer la commande ne publie jamais deux fois.
"""
import datetime as dt
import json
import os
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

API_URL = "https://zernio.com/api/v1"
PARIS = ZoneInfo("Europe/Paris")
RETRY_WAITS = (30, 90, 180)


class ZernioError(RuntimeError):
    pass


def _id_of(value):
    """Zernio renvoie parfois un identifiant seul, parfois l'objet complet."""
    if isinstance(value, dict):
        return value.get("_id") or value.get("id")
    return value


class Zernio:
    def __init__(self, api_key: str | None = None):
        self.key = api_key or os.environ.get("ZERNIO_API_KEY", "")
        if not self.key:
            raise ZernioError("ZERNIO_API_KEY absent du fichier .env")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {self.key}"

    def _call(self, method, path, **kw):
        for attempt in range(len(RETRY_WAITS) + 1):
            r = self.session.request(method, f"{API_URL}{path}", timeout=60, **kw)
            temporary = r.status_code == 429 or r.status_code >= 500
            if r.ok:
                return r.json() if r.content else {}
            if temporary and attempt < len(RETRY_WAITS):
                print(f"    … Zernio occupé ({r.status_code}), nouvel essai dans {RETRY_WAITS[attempt]} s")
                time.sleep(RETRY_WAITS[attempt])
                continue
            raise ZernioError(f"Zernio {r.status_code} sur {path} : {r.text[:300]}")
        raise ZernioError(f"Zernio : échec répété sur {path}")

    def youtube_account(self) -> dict:
        forced = os.environ.get("ZERNIO_YOUTUBE_ACCOUNT_ID")
        for acc in self._call("GET", "/accounts").get("accounts", []):
            if acc.get("platform") == "youtube" and acc.get("isActive", True):
                if not forced or _id_of(acc.get("_id")) == forced:
                    return acc
        raise ZernioError("aucune chaîne YouTube connectée sur Zernio")

    def upload(self, path: Path) -> str:
        info = self._call("POST", "/media/presign", json={"filename": path.name, "contentType": "video/mp4"})
        with open(path, "rb") as f:
            r = requests.put(info["uploadUrl"], data=f, headers={"Content-Type": "video/mp4"}, timeout=600)
        if not r.ok:
            raise ZernioError(f"envoi de {path.name} refusé ({r.status_code}) : {r.text[:200]}")
        return info["publicUrl"]

    def schedule(self, entry: dict, video_url: str, when: dt.datetime, account: dict) -> dict:
        body = {
            "content": entry["youtube_description"],
            "mediaItems": [{"type": "video", "url": video_url}],
            "platforms": [{
                "platform": "youtube",
                "accountId": _id_of(account.get("_id")),
                "platformSpecificData": {
                    "title": entry["youtube_title"],
                    "visibility": "public",
                    "categoryId": "10",          # catégorie YouTube « Musique »
                    "madeForKids": False,
                },
            }],
            "tags": entry["youtube_tags"],
            "timezone": "Europe/Paris",
            "scheduledFor": when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        profile = _id_of(account.get("profileId"))
        if profile:
            body["profileId"] = profile
        return self._call("POST", "/posts", json=body)


def next_slots(queue: list[dict], count: int, now: dt.datetime | None = None) -> list[dt.datetime]:
    """Prochains créneaux libres : un par jour à PUBLISH_TIME."""
    hh, mm = (int(x) for x in os.environ.get("PUBLISH_TIME", "18:00").split(":"))
    now = now or dt.datetime.now(PARIS)
    taken = {dt.datetime.fromisoformat(e["scheduled_for"]).date() for e in queue if e.get("scheduled_for")}
    day = now.date()
    if now >= now.replace(hour=hh, minute=mm) - dt.timedelta(minutes=30):
        day += dt.timedelta(days=1)
    slots = []
    while len(slots) < count:
        if day not in taken:
            slots.append(dt.datetime.combine(day, dt.time(hh, mm), PARIS))
        day += dt.timedelta(days=1)
    return slots


def publish_queue(out: Path, dry_run=False) -> int:
    path = out / "queue.json"
    if not path.exists():
        print("Aucune vidéo générée.")
        return 0
    queue = json.loads(path.read_text(encoding="utf-8"))
    pending = [e for e in queue if not e.get("scheduled_for") and (out / e["video"]).exists()]
    if not pending:
        print("Rien de nouveau à programmer.")
        return 0
    slots = next_slots(queue, len(pending))
    client = None if dry_run else Zernio()
    account = None if dry_run else client.youtube_account()
    done = 0
    for entry, when in zip(pending, slots):
        if dry_run:
            print(f"  ~ {entry['youtube_title']}\n      serait programmé le {when:%d/%m à %H:%M}")
            continue
        try:
            print(f"  ↑ {entry['youtube_title']} : envoi…")
            res = client.schedule(entry, client.upload(out / entry["video"]), when, account)
        except ZernioError as exc:
            print(f"  ✗ {exc}")
            continue
        post = res.get("post", res)
        entry["scheduled_for"] = when.isoformat()
        entry["post_id"] = post.get("_id") or post.get("id")
        path.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  ✓ programmé le {when:%d/%m à %H:%M}")
        done += 1
    return done
