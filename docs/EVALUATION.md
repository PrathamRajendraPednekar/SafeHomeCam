# Evaluation

**Real-world accuracy is unknown.** The gesture images were used to train the
model, all appear to come from a few short sessions, and no live recording has
been labelled. The figures below show how the software behaves on that data only.

Results: [benchmark](results/benchmark.json),
[evaluation as labelled](results/evaluation-as-labelled.json),
[evaluation relabelled](results/evaluation-relabelled.json).

## Why were 39% of `Unknown` images accepted?

Mostly because of labelling. The folder holds 10 recordings, and three of them
(5, 6 and 7: 416 of 992 images) show a raised thumb, which is the ThumbsUp gesture.

| At the default threshold of 0.8 | Accepted |
| --- | --- |
| `Unknown` as labelled | 383 of 992 (38.6%) |
| Without the three thumb recordings | 90 of 576 (15.6%) |

The remaining errors are real: 74 closed-hand images seen as Call (64 of them
from one recording), 8 fists seen as Danger, and 8 V signs seen as Help.

The relabelling was judged by eye and should be confirmed by the project owner.
`Data/` was not changed; the evaluator records the change in its output.

## Frames and events

A frame is one image. An event needs five agreeing frames and a 3 second hold,
so a few wrong frames do not raise an alert. Each recording was replayed through
the real filter and event rules. The camera, hand finding and faces are not tested.

Relabelled data, 3,579 gesture images and 576 others:

| Threshold | Frame precision | Frame recall | Others accepted | Events right / wrong / missed |
| --- | --- | --- | --- | --- |
| 0.5 | 0.885 | 0.994 | 76.2% | 23 / 0 / 0 |
| 0.7 | 0.951 | 0.977 | 31.1% | 23 / 0 / 0 |
| **0.8** | 0.974 | 0.965 | 15.6% | 22 / 0 / 1 |
| 0.9 | 0.987 | 0.954 | 7.8% | 22 / 0 / 1 |
| 0.95 | 0.997 | 0.951 | 1.7% | 22 / 0 / 1 |

At 0.8 that is an event precision of 1.00, recall of 0.96 and F1 of 0.98. With the
original labels it is 0.91, 1.00 and 0.95, with two thumb recordings counted as
false alarms. These are not real-world scores.

- 14 of the 39 recordings were too short to complete a hold and are left out.
- No false events in the other poses means little: only 12 seconds were long enough to test.
- The missed event is recording 5, a tilted thumb, of which 31% of frames were accepted.

**The default stays at 0.8.** A higher value rejects more wrong frames here, but
this data cannot show how many live gestures it would lose. In
earlier screenshots, correct gestures scored as low as 0.38.

The replay starts from saved crops, so it does not include the later check that ignores V
signs and pointing. See [DETECTION.md](DETECTION.md#v-signs-and-pointing).

## Speed

These were measured before the test image was replaced by a public one
(`tests/assets/benchmark.jpg`).

One Windows 11 laptop, CPU only, simulated 30 fps camera, one run of 25 seconds.

| Measure | Result |
| --- | --- |
| Frames per second | 23.2 |
| Gesture detection per frame: mean / median / p95 | 39 / 45 / 53 ms |
| Frame captured to event saved, median | 59 ms |
| Gesture first seen to event saved, median (4 events) | 3.23 s, including the 3 s hold |
| CPU, share of the whole computer | 18% |
| Peak RAM, including the face process | 851 MB |

RAM counts memory shared by the two processes twice.

## Metrics that stay unavailable

The software returns no value, and says why, until there is enough evidence:

- **Precision of live events**: needs 20 reviewed events.
- **False alarms per monitored hour**: needs 8 monitored hours, with every event reviewed.
- **Live recall and F1**: event history cannot show gestures that were missed. They
  need a labelled test session.

## Measuring it properly

1. Get consent from several people, not only those in the training images.
2. Record each gesture and many everyday poses in different rooms, light and
   distances. Hold each for at least 4 seconds. Never train on these recordings.
3. Save them as in `Data/`, then run
   `python tools/evaluate.py --data PATH --held-out --output results.json`.
4. For false alarms per hour, run normally for at least 8 hours and review every event.

## Requirements for a "no gesture" class

The model has five outputs and must always pick one, so a threshold is only a
partial fix. Retraining should include:

- a sixth class with everyday hands: resting, typing, holding objects, waving,
  pointing, fists, V signs, partly hidden hands and hands near the face
- at least as many images as the largest gesture class, from several people,
  both hands, and varied light and backgrounds
- the three thumb recordings removed from `Unknown` or moved to ThumbsUp
- the same crops with landmarks drawn, as the live pipeline uses
- training and test sets split by person and recording, never by image, because
  neighbouring frames are nearly identical

Then update `labels.txt` (labels without an action are ignored by the event
rules), run `tools/convert_tflite.py`, and compare on held-out recordings.

## Face recognition can be fooled

There is no liveness check. A printed photo, a phone screen or a video of the
owner may be accepted, and could switch SafeHouse Mode off. Similar-looking people
may be confused. This was not tested, so no error rate is claimed. Needing two
recent results and the owner alone in view does not stop a photo.

Do not use it as a lock. A stronger design would add a PIN or a trusted device,
or a depth camera or tested liveness check.
