from pydantic import Field

from ...core.validation import Payload

PASSWORD = Field(min_length=12, max_length=128)
CODE = Field(pattern=r"^\d{6}$")

class Login(Payload):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, pattern=r"^\d{6}$")

class ChangePassword(Payload):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = PASSWORD

class TotpSetup(Payload):
    password: str = Field(min_length=1, max_length=128)

class TotpEnable(Payload):
    code: str = CODE

class TotpDisable(Payload):
    password: str = Field(min_length=1, max_length=128)
    code: str = CODE
