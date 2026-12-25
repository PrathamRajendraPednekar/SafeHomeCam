# Security and privacy

## Using Twilio in a future version

The module `safehomecam/twilio_notifier.py` is kept but nothing uses it, and it
refuses to create a client. Before enabling it: create a new auth token, install
`requirements-twilio.txt`, put new values in `.env`, and follow the steps at the top
of that file. Never use an emergency service number.

## How data is handled

- Camera frames are processed on this computer. SafeHomeCam does not upload them.
- No SMS or calls can be sent by this version. Alerts are kept as a simulated list.
- Image recording is off unless enabled in `.env`.
- The dashboard only accepts connections from this computer and has no login. The
  video preview also needs a random address that changes at every start.
- The camera stops two minutes after the last dashboard tab closes.
- Faces are recognised only for people with a recorded `consent.json`.
- The event history has no names, faces, phone numbers or images. The database
  rejects free text. The old `gesture_log.csv` does hold names; delete it if unneeded.
- The event history and any captures are unencrypted local files. Protect the
  computer account and delete them when no longer needed.
- Face recognition has no liveness check, so a photo may fool it. See
  [docs/EVALUATION.md](docs/EVALUATION.md#face-recognition-can-be-fooled).
- `encodings.pkl` is not used. Never load pickle files from others: they can run code.

## Known dependency advisories

TensorFlow 2.15 is kept because the bundled model needs Keras 2. This holds
back Keras and protobuf, which have published advisories. Load only model files
you trust. Run `pip-audit` to see the current list.

## Browser demo

The [live demo](https://safehomecam.vercel.app) runs both models on the visitor's device.
Its content security policy only allows requests to the demo's own server, which holds
static files. Events are kept in the memory of the tab. `.vercelignore` is an allow-list,
so training images, face data, databases and `.env` files are never uploaded.

## Reporting a problem

Please use GitHub's private vulnerability reporting, or open an issue without
including personal data or credentials.

This is a student project, not a certified alarm. Do not rely on it for emergencies.
