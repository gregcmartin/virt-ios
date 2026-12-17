---
name: touch
description: Validate a single native button tap with the included UIKit counter.
---
# Test one touch

Use `list_apps(query="org.vios.Touch")`. If absent, ask the operator to build and install the local sample. Launch that bundle, verify `foreground`, then call `read_screen`. Record its PID, the counter value and the unique “Test touch” label.

Call `tap_label` once with that bundle ID and label. Read again until the counter advances by exactly one in the same process. Report the two values. If the process changes or the reply is lost, stop and inspect. Repeating the tap invalidates the test.
