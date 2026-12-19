"""Time based one time passwords with replay protection."""
import time

import pyotp

from ...core.crypto import decrypt
from ...models import User

def verify(user: User, code: str) -> bool:
    """Accept the current step or one either side, and never the same step twice."""
    totp = pyotp.TOTP(decrypt(user.totp_secret_encrypted))
    now = int(time.time()) // totp.interval
    for step in (now - 1, now, now + 1):
        if pyotp.utils.strings_equal(totp.generate_otp(step), code):
            if user.totp_last_step is not None and step <= user.totp_last_step:
                return False
            user.totp_last_step = step
            return True
    return False
