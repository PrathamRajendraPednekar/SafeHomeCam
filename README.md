<p align="center"><img src="docs/images/banner.png" alt="SafeHomeCam: hold a hand gesture for three seconds, raise an alert, keep the video at home" width="100%"></p>

<p align="center">
  <img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white">
  <img alt="TensorFlow Lite" src="https://img.shields.io/badge/TensorFlow-Lite-FF6F00?logo=tensorflow&logoColor=white">
  <img alt="MediaPipe" src="https://img.shields.io/badge/MediaPipe-Hands-0097A7?logo=google&logoColor=white">
  <img alt="OpenCV" src="https://img.shields.io/badge/OpenCV-4.10-5C3EE8?logo=opencv&logoColor=white">
  <img alt="Streamlit" src="https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?logo=streamlit&logoColor=white">
  <img alt="JavaScript" src="https://img.shields.io/badge/JavaScript-Browser%20demo-F7DF1E?logo=javascript&logoColor=black">
</p>

<p align="center">
  <a href="https://safehomecam.vercel.app"><img alt="Open the live demo" src="https://img.shields.io/badge/Live%20demo-safehomecam.vercel.app-34CCDE?style=for-the-badge&logo=vercel&logoColor=white"></a>
  <a href="https://www.youtube.com/watch?v=MvPr1x2mDaw&t=19s"><img alt="Watch the video" src="https://img.shields.io/badge/Video-YouTube-E5484D?style=for-the-badge&logo=youtube&logoColor=white"></a>
</p>

SafeHomeCam is a home safety monitor that you control with your hand. Hold a gesture in
front of a webcam for three seconds and it raises an alert. All video is processed on
your own device.

**No camera?** Open the [live demo](https://safehomecam.vercel.app/#live), choose **Test photos**,
and the real model will read a hand in your browser.

## Contents

[Problem](#the-problem) · [Features](#features) · [Gestures](#gestures) · [Screenshots](#screenshots) ·
[Architecture](#architecture) · [How recognition works](#how-recognition-works) · [Performance](#performance) ·
[Installation](#installation) · [Privacy](#privacy-and-security) · [Limitations](#limitations-and-next-steps)

## The problem

In an emergency at home, reaching a phone, unlocking it or speaking is not always
possible. Many home cameras add a second problem: they send private video to someone
else's server.

SafeHomeCam explores a different approach. A visible, silent hand signal is enough to ask
for help, a deliberate three second hold filters out most accidental poses, and the video
stays on the device that recorded it.

## Features

- **Five hand gestures** for help, a call, danger, and switching SafeHouse mode on or off.
- **SafeHouse mode**, which alerts when someone who is not enrolled is seen. Only the
  recognised owner, alone in view, can switch it.
- **Three video privacy modes**, with the surroundings hidden by default.
- **Dashboard** with live monitoring, searchable history, event review, analytics and
  measured AI performance.
- **Local event history** in SQLite with CSV export and automatic deletion after 30 days.
- **Browser version** that runs the same gesture model with no installation.
- **168 automated tests**: 162 for the Python app and 6 for the browser rules.

SMS and phone calls are simulated. This version cannot contact anyone.

## Gestures

Hold one hand about a metre from the camera. Hold is not a sixth gesture: it is the
confirmation step that every gesture goes through.

<table>
  <tr>
    <td align="center" width="33%"><img src="docs/images/gesture-help.png" alt="Drawing of an open palm" width="100%"><br><b>1. Help</b><br>Alarm sound, simulated SMS to the owner</td>
    <td align="center" width="33%"><img src="docs/images/gesture-call.png" alt="Drawing of a hand with thumb and little finger out" width="100%"><br><b>2. Call</b><br>Simulated call and SMS to the owner</td>
    <td align="center" width="33%"><img src="docs/images/gesture-danger.png" alt="Drawing of a closed fist" width="100%"><br><b>3. Danger</b><br>Alarm sound, owner and second contact alerted</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/gesture-thumbs-up.png" alt="Drawing of a thumb up" width="100%"><br><b>4. Thumbs Up</b><br>SafeHouse mode on, owner only</td>
    <td align="center"><img src="docs/images/gesture-thumbs-down.png" alt="Drawing of a thumb down" width="100%"><br><b>5. Thumbs Down</b><br>SafeHouse mode off, owner only</td>
    <td align="center"><img src="docs/images/gesture-hold.png" alt="Drawing of a hand inside a progress ring" width="100%"><br><b>6. Hold</b><br>Keep any gesture still for 3 seconds to confirm it</td>
  </tr>
</table>

<sub>These are illustrations from the app, not detection results.</sub>

## Screenshots

Every image below is a real capture of the running application. The history and
analytics show the app's built-in simulated data.

<table>
  <tr>
    <td width="50%"><img src="docs/images/command-center.png" alt="Command center with system state, activity and recent events"><br><b>Command Center</b></td>
    <td width="50%"><img src="docs/images/live-monitor.png" alt="Live monitor recognising an open palm as Help"><br><b>Live Monitor</b>, reading a test photo</td>
  </tr>
  <tr>
    <td><img src="docs/images/event-history.png" alt="Event history with timeline, table and details"><br><b>Event History</b></td>
    <td><img src="docs/images/analytics.png" alt="Analytics with daily events and a weekly heat map"><br><b>Analytics Dashboard</b></td>
  </tr>
  <tr>
    <td><img src="docs/images/ai-performance.png" alt="AI performance with speed and threshold charts"><br><b>AI Performance</b></td>
    <td><img src="docs/images/privacy-settings.png" alt="Privacy and settings page"><br><b>Privacy and Settings</b></td>
  </tr>
</table>

### Video privacy modes

<table>
  <tr>
    <td width="33%"><img src="docs/images/mode-surroundings.png" alt="Only the hand is sharp, the rest is blurred"><br><b>Hide surroundings</b> (default)</td>
    <td width="33%"><img src="docs/images/mode-landmarks.png" alt="Only hand points on a dark background"><br><b>Hand outline only</b></td>
    <td width="33%"><img src="docs/images/mode-full.png" alt="Unchanged picture with hand points"><br><b>Full video</b></td>
  </tr>
</table>

<sub>For these captures a still photo replaced the camera; the detections are genuine. Hand photos:
Google MediaPipe, Apache License 2.0.</sub>

### In the browser

<img src="docs/images/web-detection.png" alt="Browser demo recognising a thumb up in a test photo">

## Architecture

```mermaid
flowchart TB
    subgraph local["Python app, on your computer"]
        cam["Webcam"] --> hands["MediaPipe<br>hand landmarks"]
        hands --> crop["Square crop<br>with landmarks drawn"]
        crop --> shape["Pose check<br>V signs ignored"]
        shape --> model["TFLite gesture model<br>Keras fallback"]
        model --> filter["Stability filter<br>5 agreeing frames, 80%"]
        cam --> face["Face recognition<br>separate process, optional"]
        filter --> rules["Event rules<br>3 s hold, 5 s cooldown"]
        face --> rules
        rules --> alarm["Alarm sound"]
        rules --> db[("SQLite history")]
        rules --> sms["Simulated SMS and calls"]
        db --> dash["Streamlit dashboard<br>127.0.0.1 only"]
    end
    subgraph web["Browser demo, on the visitor's device"]
        wcam["Camera or test photo"] --> whands["MediaPipe<br>WebAssembly"]
        whands --> wmodel["Same pose check and<br>TFLite model, LiteRT.js"]
        wmodel --> wrules["Same filter and rules<br>in JavaScript"]
        wrules --> wdash["Dashboard<br>memory only"]
    end
    vercel["Vercel<br>static files only"] -.-> web
```

### What runs where

| Feature | [Live demo](https://safehomecam.vercel.app) | Python app |
| --- | --- | --- |
| Gesture recognition | Yes, in the browser | Yes |
| Hold, cooldown and alert rules | Yes | Yes |
| Video privacy modes | Yes | Yes |
| Owner face recognition | Simulated with a switch | Yes, after enrolment |
| Event history | Until the tab closes | Saved in SQLite |
| Photos of unknown people | No | Optional, off by default |

**Why not host the Python app?** It reads a webcam attached to the computer it runs on,
Streamlit needs a permanent connection, and face recognition needs a long-running process.
Serverless functions offer none of these. Moving the model into the browser also means
that video never has to be uploaded.

## Technology

| Area | Tools |
| --- | --- |
| Computer vision | OpenCV, MediaPipe, cvzone |
| Machine learning | TensorFlow, Keras, TensorFlow Lite, Google Teachable Machine |
| Face recognition | face_recognition, dlib |
| Dashboard and storage | Streamlit, Plotly, SQLite |
| Browser demo | JavaScript, MediaPipe Tasks, LiteRT.js, WebAssembly, esbuild, Vercel |
| Testing | pytest, Node test runner |

## How recognition works

1. **Find the hand.** MediaPipe locates 21 points on up to two hands.
2. **Prepare the picture.** The points are drawn on the hand, which is cropped and centred
   on a white square, exactly like the training images.
3. **Classify.** A network trained with Google Teachable Machine scores five classes:
   Help, Call, Danger, ThumbsUp and ThumbsDown.
4. **Reject other poses.** A V sign or a pointing finger (index finger straight, ring and
   little finger folded) is ignored, because no gesture has that shape.
5. **Stabilise.** Five frames in a row must agree, with an average confidence of at least
   80%. Two hands showing different gestures are rejected.
6. **Hold.** The gesture must continue for three seconds. The same gesture then has a
   five second cooldown.
7. **Check the owner.** SafeHouse mode changes only if two recent face results show the
   owner and nobody else.

Details are in [docs/DETECTION.md](docs/DETECTION.md).

## Performance

Measured on one Windows 11 laptop, CPU only, at 640x480 with a simulated 30 fps camera.

| Measure | Result |
| --- | --- |
| Frames per second | **23.2**, up from 7.5 before optimisation |
| Longest pause between frames | 59 ms, down from 373 ms |
| Gesture model, median | 1.8 ms with TFLite, 67.8 ms with Keras |
| Detection per frame, median | 45 ms (95% within 53 ms) |
| Gesture first seen to event saved | 3.23 s, including the 3 s hold |
| CPU and peak memory | 18% of the computer, 851 MB |

**Accuracy in real homes has not been measured.** Replaying saved recordings through the
event rules gave 20 correct events, 2 wrong and none missed, but those images were also
used for training. See [docs/EVALUATION.md](docs/EVALUATION.md) for the method and its limits.

**Browser and desktop agree** on the demo's four test photos:

| Test photo | Desktop | Browser |
| --- | --- | --- |
| Open palm | Help, 91% | Help, 85% |
| Thumb up | Thumbs up, 100% | Thumbs up, 100% |
| Thumb down | Thumbs down, 96% | Thumbs down, 83% |
| V sign | Ignored | Ignored |

On the same laptop the browser needed about 75 to 100 ms per frame.

## Installation

Requires **Python 3.11** and, for live monitoring, a webcam.

```bash
git clone https://github.com/PrathamRajendraPednekar/SafeHomeCam.git
cd SafeHomeCam
py -3.11 -m venv .venv            # macOS/Linux: python3.11 -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install --no-deps -r requirements-face.txt
python Main.py dashboard
```

The dashboard opens at http://127.0.0.1:8501 in demo mode, without using the camera.
Choose **Live** in the sidebar to monitor with your webcam.

| Command | What it does |
| --- | --- |
| `python Main.py` | Scripted demo in the terminal, no camera |
| `python Main.py run` | Live monitoring in a window |
| `python Main.py enroll --name "Alex"` | Enrol a consenting person |
| `python Main.py forget --name "Alex"` | Erase that person's enrolment |
| `python Main.py events list --type Help` | Search the history (also `review`, `export`, `delete`) |
| `python Main.py stats` | Event and performance summary as JSON |

To use SafeHouse mode, copy `.env.example` to `.env` and set `OWNER_NAME` to an enrolled person.

<details>
<summary><b>Tests and the browser demo</b></summary>

```bash
pip install -r requirements-dev.txt
python -m pytest

cd web                            # needs Node.js 20 or newer
npm ci
npm test
npm run build                     # creates web/dist, ready for any static host
```

`vercel.json` holds the hosting settings, and `.vercelignore` limits what is uploaded.

</details>

## Privacy and security

- Video is processed on the device and never uploaded, in both versions.
- The camera starts only when you press a button.
- Event history holds no names, faces or images.
- Saving images of unknown people is off unless you enable it.
- The dashboard accepts connections from the same computer only.
- Faces are recognised only for people who were enrolled with recorded consent.
- The demo's security policy blocks requests to any other server.

Read [SECURITY.md](SECURITY.md) for details.

## Limitations and next steps

- **No "no gesture" class.** The model always picks one of five. V signs and pointing are
  filtered out by finger position, but other poses can still cause false alerts. The next
  version needs a sixth class.
- **Narrow training data.** Images come from a few short sessions. More people, rooms and
  lighting are needed, with a separate test set.
- **Faces can be fooled.** A photo of the owner may be accepted. Liveness detection or a
  PIN would help.
- **Hands are not matched to faces.** Someone out of view could make the owner's gesture.
- **Alerts are simulated.** Real messages would need consent, rate limits and verified contacts.

This is a student project, not a certified alarm. Do not rely on it in an emergency.

## Author

Built by [Pratham Pednekar](https://github.com/PrathamRajendraPednekar).
