"""Opens a gate through Home Assistant when a camera reads an allowed number plate."""

import os

# ONNX Runtime sends usage data to Microsoft by default (seen with version 1.32).
# It reads this once, when it is first imported, so it must be set here.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
