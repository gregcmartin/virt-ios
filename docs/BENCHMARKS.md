# Native agent benchmark v1

This project provides a repeatable test for a local MCP client. It measures observations and verified input without a model, credentials or network requests from the sample. No cross-project speed comparison has been established.

| Command | Workload |
| --- | --- |
| `make bench-agent` | 100 synthetic edits to a 100-row list. Checks the exact changed row on each update. |
| `make bench-agent-live` | Three rounds on the already open UIKit Touch counter through a separate MCP process. |
| `./virt-ios device lab benchmark --live --rounds 10` | Same workload on a named phone with a fixed number of rounds. |
| `./virt-ios device demo benchmark --live --paired lab` | Concurrent reads on two phones. Only lab receives a tap. |
| `make test-workflow` | Restarts only Touch twice, records one tap, restarts the MCP process and replays it against the reset counter. |

For live runs [install the sample](SETUP.md#install-a-developer-built-app), launch it first, close the viewer and let the phone settle. The benchmark narrows access to `org.vios.Touch`. Each round reads a full tree, sends one state-bound label tap, waits for exactly one counter increment, attempts the old state again and expects a stale-state refusal. An independent full read must still show only one increment. The benchmark stops on the first failed assertion, uncertain tap or change of process. A failure counts as a failed trial. Never run it on a purchase or social workflow.

Compare the same host, iOS build, sample version, thread setting, warm-up, background load, rounds and transport. Report failures, median and nearest-rank p95. Payload sizes are compact UTF-8 JSON before transport framing. The delta reports only changed controls and removed indices. Full and incremental observations both query the guest. A smaller payload alone says nothing about guest speed or model accuracy.

## Check isolation

Open Touch on two [separate phones](DEVICES.md) and close both viewers. The paired test starts two MCP servers, scopes both to Touch and sets the first server to read-only. It reads the two screens concurrently before and after one state-bound tap on the target named by `--paired`. It requires one increment on the target, stable process IDs and an unchanged semantic fingerprint on the observer. The elapsed time includes the slower of the two readbacks. A background change on either phone can fail this test.

## Reference run

The development guest ran iOS 27.0.1, four rendering threads and a seven-element build of Touch while another Ubuntu VM was compiling. Three of three increments and three of three stale rejections were verified. Median full observation size was 1,543 bytes. The median delta was 256 bytes. Median tap-to-verified time was 15.18 seconds, with a 28.30-second slowest round. Treat three rounds as a functional smoke test. The public sample has fewer controls, so its response sizes can differ.

Live workflow recording and replay each advanced the counter from zero to one in a distinct Touch process with a new MCP session. These tests do not establish third-party app compatibility.

## Two-phone run

Two virtual iPhones running iOS 27.0.1 shared an Apple silicon host. Each had its own 32 GiB Ubuntu VM. The observer ran the development sample. The new headless guest used two rendering threads and the four-control public sample. The target advanced from zero to one while the observer stayed at one with its original fingerprint. Tap to paired readback took 45.21 seconds on this first-boot workload.

The live checkpoint at zero took 10.87 seconds. Rollback after the trial took 23.22 seconds, including the automatic recovery checkpoint. These times exclude clock synchronization, reconnect and verification. Both the rendered display and a fresh MCP session showed zero again. The host reported a pending review. These are individual functional checks on one host.
