# How it works

![The camera sends pictures to the Raspberry Pi. If the plate is on the list, the Pi tells Home Assistant, which switches the relay. The relay is wired to the "open" input of the gate motor.](images/setup.svg)

A camera at the gate films the car. The Raspberry Pi finds the plate, reads it and compares it
with your list. If it is on the list, Home Assistant closes a relay for one second, like a push
button, and the motor opens the gate.

Everything runs in your home network. Pictures are not stored. [setup.md](setup.md) lists the
parts.

## Where it looks in the picture

The model that finds plates makes its picture small: 384 px wide. In one look at the full
picture, a plate 80 px wide shrinks to 24 px and is often missed. So the program looks at smaller
areas. Two modes do this:

![Left: one fixed area in the middle of the picture. Right: a smaller area around the plate.](images/search-modes.jpg)

### The scan looks at 9 areas of one picture

Each area shares half its size with the next one. A plate that is cut in one area is whole in
another. Here only the centre area shows the whole plate.

![The same picture 9 times, each with another search area. Only area 5 contains the whole plate and reads WV374ZT.](images/scan-areas.jpg)

A cut plate never counts. If the plate is missed 3 times, the 9 areas are searched again. This
also happens every 5 seconds, in case a second car arrives. Without the street at the top of the
picture (`roi: [0.0, 0.3, 1.0, 0.7]`) there are 6 areas. The settings are in
[deploy.md](deploy.md#search-for-the-plate-in-a-large-area).

## From picture to text

| | Step |
|---|---|
| <img src="images/step-1-area.jpg" width="230" alt="Part of the picture around the car"> | **Cut out the area.** The program copies the area to search from the picture. Here it is the part around the plate, 464 x 387 px. |
| <img src="images/step-2-find.jpg" width="230" alt="The same part on a square picture, with a box around the plate"> | **Find the plate.** The area is resized to 384 x 384 px, with grey bars to keep its shape. A detection model (YOLOv9) returns a box around each plate and a confidence. It must be 0.4 or more. Here it is 0.75. This model does not read the text. |
| <img src="images/step-3-plate.jpg" width="230" alt="Only the plate"> | **Isolate the plate.** The box is cut out of the original area, not out of the small copy, so no detail is lost. Here the plate is 119 x 39 px. |
| <img src="images/step-4-ocr-input.jpg" width="230" alt="The plate, stretched"> | **Prepare it for the OCR.** The plate is stretched to 128 x 64 px, the size that the OCR model expects. |
| <img src="images/step-5-characters.png" width="230" alt="W V 3 7 4 Z T and three empty places"> | **Read the characters.** The OCR model reads the whole plate at once. It has 10 places, and for each one it gives a character or "empty", with a confidence. The weakest place decides. Here it is 0.999, and the program asks for 0.85. |

## When the gate opens

One good read is not enough. Each read must pass these checks:

- The plate is not cut and is 50 px wide or more.
- Every character has a confidence of 0.85 or more.
- The text has the Italian format: two letters, three digits, two letters. The letters I, O, Q
  and U are not used.
- The text is exactly the same as a plate on your list. The program never corrects a character.

The same plate must be read in 3 different pictures within 10 seconds. A clear read of a plate
that differs by one or two characters sets the count back to zero.

After an opening, the program waits 60 seconds before the next one, and the same plate must be
out of view for 30 seconds. So a parked car opens the gate once.

The car and its plate in the pictures are a drawing. The boxes, texts and confidences are the
output of version 0.2.0 for it.
