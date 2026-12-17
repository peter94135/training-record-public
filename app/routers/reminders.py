"""Durable one-shot rest reminders for subscribed devices."""
import base64
import hashlib
import hmac
import json
import logging
import time
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from py_vapid import Vapid, VapidException
from pywebpush import WebPushException, webpush
from sqlalchemy import delete
from sqlmodel import Session, select

from app.auth import require_auth
from app.config import get_settings
from app.db import get_engine, get_session
from app.models import RestReminder
from app.schemas import Input

router = APIRouter(prefix="/api/reminders", dependencies=[Depends(require_auth)])
logger = logging.getLogger(__name__)


def vapid():
    # A separate deterministic P-256 key survives container replacement with the signing secret.
    digest = hmac.digest(get_settings().signing_secret.encode(), b"training-web-push-v1", "sha256")
    order = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
    return Vapid(ec.derive_private_key(int.from_bytes(digest, "big") % (order - 1) + 1, ec.SECP256R1()))


@router.get("/key")
def public_key():
    raw = vapid().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return {"key": base64.urlsafe_b64encode(raw).decode().rstrip("=")}


class Keys(Input):
    auth: str = Field(pattern=r"^[A-Za-z0-9_-]{22}$")
    p256dh: str = Field(pattern=r"^[A-Za-z0-9_-]{87}$")


class Subscription(Input):
    endpoint: str = Field(max_length=4096)
    keys: Keys
    expirationTime: float | None = None


class Reminder(Input):
    subscription: Subscription
    due: int | None


@router.put("")
def schedule(body: Reminder, request: Request, session: Session = Depends(get_session)):
    endpoint = urlsplit(body.subscription.endpoint)
    trusted = ("push.apple.com", "push.services.mozilla.com", "fcm.googleapis.com", "notify.windows.com")
    if endpoint.scheme != "https" or not any(endpoint.netloc == h or endpoint.netloc.endswith("." + h) for h in trusted) or "@" in endpoint.netloc:
        raise HTTPException(422, "不支援此通知服務")
    device = hashlib.sha256(body.subscription.endpoint.encode()).hexdigest()
    row = session.get(RestReminder, device)
    now = time.time()
    if body.due is not None and body.due > now + 24 * 3600:
        raise HTTPException(422, "休息提醒超出可排程時間")
    if body.due is None:
        if row:
            session.delete(row)
    else:
        row = row or RestReminder(device=device)
        row.due = max(int(now), body.due)
        row.subscription = body.subscription.model_dump_json(exclude_none=True)
        host = urlsplit(request.headers.get("origin") or str(request.base_url)).hostname
        row.subject = get_settings().vapid_subject or f"https://{host}"
        session.add(row)
    session.commit()
    return {"ok": True}


def dispatch_due():
    now = int(time.time())
    with Session(get_engine()) as session:
        reminders = session.exec(select(RestReminder).where(RestReminder.due <= now)).all()
        for row in reminders:
            if now - row.due <= 60:
                try:
                    with requests.Session() as transport:
                        transport.max_redirects = 0
                        webpush(json.loads(row.subscription), data="rest", vapid_private_key=vapid(),
                                vapid_claims={"sub": row.subject}, ttl=30, timeout=5,
                                headers={"Urgency":"high"}, requests_session=transport)
                except (WebPushException, VapidException, requests.RequestException, ValueError) as error:
                    status = getattr(getattr(error, "response", None), "status_code", None)
                    logger.warning("休息推播失敗 (HTTP %s)", status)
                    if status is None or status == 429 or status >= 500:
                        continue
            session.exec(delete(RestReminder).where(RestReminder.device == row.device, RestReminder.due == row.due))
            session.commit()
