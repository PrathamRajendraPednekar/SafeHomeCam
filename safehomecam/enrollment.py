"""Consent-based face enrollment. Images stay in a local, git-ignored folder."""
import json
import re
import shutil
from datetime import datetime, timezone

CONSENT_FILE = "consent.json"
CONSENT_PHRASE = "I CONSENT"
CONSENT_TEXT = """SafeHomeCam will store face images of '{name}' in:
  {folder}
They are used only on this computer, to recognise this person on camera.
They are never uploaded, and can be erased with: python Main.py forget --name "{name}"
The person being enrolled must agree to this themselves."""
IMAGE_TYPES = {".jpg", ".jpeg", ".png"}


def person_folder(faces_dir, name):
    if (not re.fullmatch(r"\w[\w .-]{0,49}", name) or name[-1] in " ."
            or name.lower() == "unknown"):
        raise ValueError("Use a name of up to 50 letters, digits, spaces, dots or dashes "
                         "('Unknown' is reserved).")
    return faces_dir / name


def ask_consent(faces_dir, name):
    folder = person_folder(faces_dir, name)
    print(CONSENT_TEXT.format(name=name, folder=folder))
    return input(f"Type '{CONSENT_PHRASE}' to agree: ").strip() == CONSENT_PHRASE


def record_consent(faces_dir, name):
    folder = person_folder(faces_dir, name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / CONSENT_FILE).write_text(json.dumps({
        "name": name, "consented_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }), encoding="utf-8")
    return folder


def import_images(source, folder):
    """Copy face images into the enrollment folder; originals are left alone."""
    images = [p for p in sorted(source.iterdir()) if p.suffix.lower() in IMAGE_TYPES]
    if source.resolve() != folder.resolve():
        for image in images:
            shutil.copy2(image, folder / image.name)
    return len(images)


def enrolled_images(faces_dir):
    """Yield (name, image path) for people with recorded consent only."""
    if not faces_dir.is_dir():
        return
    for folder in sorted(p for p in faces_dir.iterdir() if p.is_dir()):
        if not (folder / CONSENT_FILE).is_file():
            print(f"[ENROLL] skipping '{folder.name}': no recorded consent")
            continue
        for image in sorted(folder.iterdir()):
            if image.suffix.lower() in IMAGE_TYPES:
                yield folder.name, image


def forget(faces_dir, name):
    """Erase one person's enrollment."""
    folder = person_folder(faces_dir, name)
    if not folder.is_dir():
        return False
    shutil.rmtree(folder)
    return True
