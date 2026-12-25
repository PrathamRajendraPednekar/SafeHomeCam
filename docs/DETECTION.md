# Detection pipeline

1. **Camera**: a thread keeps only the newest frame and reopens a failed camera
   after 1, 2, 5, then 10 seconds.
2. **Hands**: MediaPipe finds up to two hands. After 2 seconds without a hand,
   frames are analysed 5 times a second instead of every frame.
3. **Gesture**: hands with a straight index finger and folded ring and little fingers (a V
   sign or pointing) are skipped, because no gesture has that shape. TFLite classifies each hand. Keras is used if the TFLite file is
   missing, broken, or older than the `.h5` model.
4. **Filter**: 5 frames in a row must agree, with average confidence of at least
   0.8. Two hands showing different confident gestures are rejected.
5. **Hold**: the gesture must be held for 3 seconds. Uncertain gaps up to 0.8 s
   are tolerated. The same gesture then has a 5 second cooldown.
6. **Faces** (optional): run in a separate local process, only if the owner is
   enrolled. Results older than 2 seconds are ignored.

Changing SafeHouse Mode needs two face results captured during the hold, both
showing the owner and nobody else. Settings are listed in `.env.example`.

## Measured speed

One Windows 11 laptop, CPU only, 640x480, one hand and one face visible, simulated
30 fps camera. Other computers will differ: run `python tools/benchmark.py`.

| Whole loop | Before | After |
| --- | --- | --- |
| Frames processed per second | 7.5 | 23.1 |
| Longest gap between frames | 373 ms | 59 ms |

| Stage | Median |
| --- | --- |
| Hand landmarks | 32.6 ms |
| Gesture model, Keras | 64.7 ms |
| Gesture model, TFLite | 1.7 ms |
| Face pass, in its own process | 310 ms |

These are single runs. Stage times were up to about 2.5 times longer when the
computer was busy.

## What was evaluated

- **TFLite float32: adopted.** Same class as Keras on all 1,150 images compared,
  with outputs within 0.00002.
- **TFLite dynamic-range quantisation: rejected.** Smaller (0.7 MB instead of
  2.1 MB), but slower here and agreed on only 98.5% of images.
- **Halving frames before hand detection: rejected.** No clear speed gain with
  the current landmark model.
- **Faster MediaPipe landmark model: not adopted.** It saves time, but its effect
  on the gesture model, which was trained on drawn landmarks, was not measured.
- **Face recognition in a thread: rejected.** dlib still stalled the main loop
  for up to 611 ms, so it uses a process.
- **Face input at half size** instead of quarter size: finding faces took 70 ms
  instead of 13 ms, but smaller faces can be found and it no longer blocks the loop.

## Confidence threshold

The default is 0.8. See [EVALUATION.md](EVALUATION.md) for the evidence and its limits.

## Known limits

- A hand is not matched to a face. If the owner is the only visible face, a hand
  from someone out of view could still change SafeHouse Mode.
- Face recognition has no liveness check: a photo of the owner may be accepted.
- Real gesture accuracy, lighting and distance have not been measured.
- Clear gestures can be rejected. In earlier screenshots, Help and ThumbsDown
  scored between 0.38 and 0.94 depending on image size. If your gestures are
  missed, lower `GESTURE_CONFIDENCE` a little and check for false alerts.

## V signs and pointing

The model has five outputs and reads a V sign as ThumbsUp with 97% confidence, and a
pointing finger with 92%, so no threshold can help. `is_other_pose` checks the hand
landmarks first. A finger counts as straight if its tip is more than 1.2 times as far from
the wrist as its middle joint, and folded if it is nearer than that joint.

Checked on every seventh saved image, with landmarks measured again: none of the 376 Help,
Call, Danger and ThumbsUp images were rejected, and 2 of 78 ThumbsDown images were. In both,
the measurement had mistaken the thumb for the index finger; the landmarks drawn by the
live pipeline were right. More than half of the Danger images could not be measured reliably.
`tests/test_photos.py` covers the public test photos.

A V sign pointing towards the camera looks shorter and may not be recognised as one.

## After retraining

Replace `Model/keras_model.h5` and `labels.txt`, then run
`python tools/convert_tflite.py`. It saves the TFLite model only if it agrees with Keras.
