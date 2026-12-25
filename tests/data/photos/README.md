# Your own test photos

Photos from your gate are the best test. Put them here and add a line to `../labels.csv`:

    file,plate,light
    2027-01-10-evening.jpg,AB123CD,night

- `light` is a group name, for example `day` or `night`. Each group gets its own result.
- One line per photo. Other plates in the photo must not be in `labels.csv`.
- The files go to Git LFS (`git lfs install` once per computer).
- Then run `just data-baseline` and commit the new `baseline.json`.

Plates are personal data. This repository is public, so do not commit photos of real cars
here. Use a private copy of it, and only photos of cars whose owners agree.
