"""Twilio voice + SMS. Swap DIALER for a fake in tests, or for another provider (e.g. Africa's Talking) later.
Env: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM (E.164), CALL_TIMEOUT (ring seconds, default 25)."""
import logging
import os

log = logging.getLogger("dialer")


class TwilioDialer:
    def configured(self) -> bool:
        return all(os.getenv(k) for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"))

    def _client(self):
        from twilio.rest import Client
        return Client(os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"])

    def call(self, to: str, url: str, status_url: str):
        try:
            c = self._client().calls.create(
                to=to, from_=os.environ["TWILIO_FROM"], url=url, method="POST", status_callback=status_url,
                status_callback_method="POST", status_callback_event=["completed"],
                timeout=int(os.getenv("CALL_TIMEOUT", "25")))
            return c.sid
        except Exception as e:
            log.warning("call failed: %s", e)
            return None

    def sms(self, to: str, body: str):
        try:
            return self._client().messages.create(to=to, from_=os.environ["TWILIO_FROM"], body=body[:1500]).sid
        except Exception as e:
            log.warning("sms failed: %s", e)
            return None


DIALER = TwilioDialer()
