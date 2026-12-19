"""Delivery of alerts to Discord, Slack and email."""
import json
import smtplib
import ssl
import urllib.request
from email.message import EmailMessage
from urllib.parse import urlsplit

WEBHOOKS = {"discord": ({"discord.com", "discordapp.com"}, "/api/webhooks/"), "slack": ({"hooks.slack.com"}, "/services/")}

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def valid_webhook(kind: str, url: str) -> bool:
    """Only the providers' own HTTPS endpoints, so this cannot be used to reach internal services."""
    hosts, prefix = WEBHOOKS[kind]
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.hostname in hosts and parts.port in (None, 443)
            and parts.path.startswith(prefix) and "@" not in parts.netloc)

def send(kind: str, config: dict, message: str) -> None:
    if kind in WEBHOOKS:
        if not valid_webhook(kind, config["url"]):
            raise ValueError("The webhook address is not allowed.")
        payload = {"content": message} if kind == "discord" else {"text": message}
        request = urllib.request.Request(config["url"], data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": "vps-control-plane"})
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=10):
            return
    email = EmailMessage()
    email["Subject"], email["From"], email["To"] = message[:150], config["sender"], config["recipient"]
    email.set_content(message)
    context = ssl.create_default_context()
    if config["port"] == 465:
        server = smtplib.SMTP_SSL(config["host"], 465, timeout=15, context=context)
    else:
        server = smtplib.SMTP(config["host"], config["port"], timeout=15)
    with server:
        if config["port"] != 465:
            server.starttls(context=context)  # credentials never travel in clear text
        if config.get("username"):
            server.login(config["username"], config.get("password", ""))
        server.send_message(email)
