"""Optional Twilio integration. Nothing in the app uses this yet.

To offer it later: install requirements-twilio.txt, set EXTERNAL_SENDING_AVAILABLE,
make build_notifier() return TwilioNotifier when ENABLE_NOTIFICATIONS=true, and let the
notifications table store a status other than 'simulated'. See SECURITY.md first.
"""
import threading
from xml.sax.saxutils import escape

EXTERNAL_SENDING_AVAILABLE = False


class TwilioNotifier:
    """Real SMS and calls. Refuses to start while external sending is switched off."""

    def __init__(self, config, client=None):
        config.validate_notifications()
        if client is None:
            if not EXTERNAL_SENDING_AVAILABLE:
                raise RuntimeError("External notifications are disabled in this version")
            from twilio.rest import Client

            client = Client(config.twilio_account_sid, config.twilio_auth_token)
        self._client = client
        self._from = config.twilio_from_number
        self._numbers = {"owner": config.owner_number, "secondary": config.secondary_number}

    def _send(self, kind, recipient, create):
        number = self._numbers.get(recipient)
        if not number:
            return "not configured"

        def job():
            try:
                create(to=number, from_=self._from)
                print(f"[NOTIFY] {kind} to {recipient}: accepted")
            except Exception as error:  # details may contain numbers, so print only the type
                print(f"[NOTIFY] {kind} to {recipient} failed: {type(error).__name__}")

        threading.Thread(target=job, daemon=True).start()
        return "queued"

    def sms(self, recipient, message):
        return self._send(
            "SMS", recipient, lambda **to: self._client.messages.create(body=message, **to))

    def call(self, recipient, message):
        twiml = f"<Response><Say>{escape(message)}</Say></Response>"
        return self._send(
            "CALL", recipient, lambda **to: self._client.calls.create(twiml=twiml, **to))
