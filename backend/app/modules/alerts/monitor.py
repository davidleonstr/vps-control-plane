"""Watches CPU, memory and disk and notifies once per sustained breach."""
import json
import socket
import time

import psutil
from sqlalchemy import select

from ...core.crypto import decrypt
from ...extensions import db, socketio
from ...models import AlertChannel, AlertEvent, AlertRule
from . import notify

INTERVAL = 20
CLEAR_MARGIN = 5  # a value must drop this far below the threshold before it can alert again
LABELS = {"cpu": "CPU", "memory": "Memory", "disk": "Disk"}

def sample() -> dict:
    return {"cpu": psutil.cpu_percent(interval=None), "memory": psutil.virtual_memory().percent,
            "disk": psutil.disk_usage("/").percent}

def deliver(message: str) -> tuple[int, int]:
    sent = failed = 0
    for channel in db.session.scalars(select(AlertChannel).where(AlertChannel.enabled.is_(True))):
        try:
            notify.send(channel.kind, json.loads(decrypt(channel.config_encrypted)), message)
            sent += 1
        except Exception:  # one broken channel must not silence the others
            failed += 1
    return sent, failed

def evaluate(values: dict, state: dict, now: float) -> list:
    """Update `state` with these readings and record an event for every new sustained breach."""
    events = []
    for rule in db.session.scalars(select(AlertRule).where(AlertRule.enabled.is_(True))):
        value = values[rule.metric]
        since, fired = state.get(rule.metric, (None, False))
        if value >= rule.threshold:
            since = since or now
            if not fired and now - since >= rule.minutes * 60:
                sent, failed = deliver(f"{LABELS[rule.metric]} on {socket.gethostname()} is at {value:.0f}% "
                                       f"(limit {rule.threshold}%).")
                event = AlertEvent(metric=rule.metric, value=round(value), threshold=rule.threshold,
                                   delivered=sent, failed=failed)
                db.session.add(event)
                events.append(event)
                fired = True
        elif value < rule.threshold - CLEAR_MARGIN or not fired:
            since, fired = None, False
        state[rule.metric] = (since, fired)
    db.session.commit()
    return events

def start(app) -> None:
    def loop():
        state: dict = {}
        psutil.cpu_percent(interval=None)
        while True:
            socketio.sleep(INTERVAL)
            with app.app_context():
                try:
                    evaluate(sample(), state, time.monotonic())
                except Exception:
                    app.logger.exception("Alert check failed")
                finally:
                    db.session.remove()

    socketio.start_background_task(loop)
