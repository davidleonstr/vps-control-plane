import json
import re
from typing import Literal

from flask import Blueprint, jsonify
from pydantic import Field
from sqlalchemy import select

from ...core.audit import record
from ...core.crypto import decrypt, encrypt
from ...core.errors import ApiError
from ...core.guard import require
from ...core.validation import Payload, body
from ...extensions import db
from ...models import AlertChannel, AlertEvent, AlertRule
from . import notify

bp = Blueprint("alerts", __name__, url_prefix="/api/alerts")
EMAIL = r"^[^@\s]{1,64}@[^@\s]{1,190}$"

class Channel(Payload):
    name: str = Field(min_length=1, max_length=64)
    kind: Literal["discord", "slack", "email"]
    url: str = Field(default="", max_length=500)
    host: str = Field(default="", max_length=253)
    port: int = Field(default=587, ge=1, le=65535)
    username: str = Field(default="", max_length=200)
    password: str = Field(default="", max_length=200)
    sender: str = Field(default="", max_length=254)
    recipient: str = Field(default="", max_length=254)

class Rule(Payload):
    threshold: int = Field(ge=1, le=100)
    minutes: int = Field(ge=0, le=120)
    enabled: bool

class Rules(Payload):
    cpu: Rule
    memory: Rule
    disk: Rule

def _channel(channel_id: int) -> AlertChannel:
    channel = db.session.get(AlertChannel, channel_id)
    if channel is None:
        raise ApiError(404, "not_found", "Channel not found.")
    return channel

@bp.get("")
@require("alerts:read")
def index():
    stored = {r.metric: r for r in db.session.scalars(select(AlertRule))}
    rules = {metric: {"threshold": stored[metric].threshold, "minutes": stored[metric].minutes,
                      "enabled": stored[metric].enabled} if metric in stored
             else {"threshold": 90, "minutes": 5, "enabled": False} for metric in ("cpu", "memory", "disk")}
    channels = db.session.scalars(select(AlertChannel).order_by(AlertChannel.id))
    events = db.session.scalars(select(AlertEvent).order_by(AlertEvent.id.desc()).limit(50))
    return jsonify(
        rules=rules,
        channels=[{"id": c.id, "name": c.name, "kind": c.kind} for c in channels],  # secrets stay server side
        events=[{"id": e.id, "metric": e.metric, "value": e.value, "threshold": e.threshold,
                 "delivered": e.delivered, "failed": e.failed, "at": e.at.isoformat()} for e in events])

@bp.put("/rules")
@require("alerts:manage")
def save_rules():
    data = body(Rules).model_dump()
    for metric, values in data.items():
        rule = db.session.get(AlertRule, metric) or AlertRule(metric=metric)
        rule.threshold, rule.minutes, rule.enabled = values["threshold"], values["minutes"], values["enabled"]
        db.session.add(rule)
    record("alerts.rules", target="thresholds", changes=data)
    return jsonify(ok=True)

@bp.post("/channels")
@require("alerts:manage")
def add_channel():
    data = body(Channel)
    if data.kind == "email":
        if not (data.host and re.match(EMAIL, data.sender) and re.match(EMAIL, data.recipient)):
            raise ApiError(422, "invalid", "Email needs a server, a sender address and a recipient address.")
        config = data.model_dump(include={"host", "port", "username", "password", "sender", "recipient"})
    else:
        if not notify.valid_webhook(data.kind, data.url):
            raise ApiError(422, "invalid", f"Paste the webhook address that {data.kind.title()} gave you.")
        config = {"url": data.url}
    channel = AlertChannel(name=data.name, kind=data.kind, config_encrypted=encrypt(json.dumps(config)))
    db.session.add(channel)
    db.session.flush()
    record("alerts.channel_add", target=channel.name, changes={"kind": channel.kind})
    return jsonify(id=channel.id), 201

@bp.delete("/channels/<int:channel_id>")
@require("alerts:manage")
def delete_channel(channel_id: int):
    channel = _channel(channel_id)
    db.session.delete(channel)
    record("alerts.channel_delete", target=channel.name)
    return jsonify(ok=True)

@bp.post("/channels/<int:channel_id>/test")
@require("alerts:manage")
def test_channel(channel_id: int):
    channel = _channel(channel_id)
    try:
        notify.send(channel.kind, json.loads(decrypt(channel.config_encrypted)), "Test alert from VPS Control Plane.")
    except Exception as error:
        record("alerts.channel_test", target=channel.name, outcome="failure")
        # The message of a network error never includes the webhook address or the password.
        raise ApiError(502, "delivery_failed", f"Delivery failed: {type(error).__name__}.") from error
    record("alerts.channel_test", target=channel.name)
    return jsonify(ok=True)
