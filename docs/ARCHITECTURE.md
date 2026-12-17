# Architecture

## From an agent request to a guest event

```text
macOS (HVF) or Linux (KVM)
    MCP client ── stdio ── Virt-IOS tools ── local approval UI
    SDL viewer ─────────── frame worker
                               │
                      loopback SSH, one VM key
                               │
    Ubuntu 26.04 ───── guest leases and lifecycle lock
           │                   │
           │          QMP ── framebuffer, touch, keyboard
           │                   │
           └── vsock ─── QEMU vresearch101 (TCG)
                               │
                         iOS and guest services
```

Both host launchers create an isolated Linux machine. Hardware acceleration applies to Ubuntu. QEMU translates the iPhone's ARM instructions in software. The macOS path uses a Linux guest on Apple silicon instead of the host's private iPhone virtualization interfaces. The program does not require passthrough of a physical phone.

[The CLI](../src/main.cpp) runs operator commands. [The Python transport](../scripts/phone.py) connects to the Ubuntu VM. [The bridge](../scripts/bridge.py) uses the upstream guest API for app records, verified foreground information and accessibility. A small whitelist permits grouped read calls to share process and connection setup. Mutations are never replayed by that path.

## Boundaries

- [The MCP server](../src/agent/server.py) exposes typed tools over standard I/O. It has no public network listener, shell, file manager, installer, arbitrary URL launcher or raw RPC tool. App discovery strips paths, signer details and container information.
- [Policy](../src/agent/policy.py) checks the expected app and PID, rejects stale or ambiguous UI, and gates reviewed actions on a local human decision. A durable directory in Ubuntu marks an attempt before the final input. OCR and label matching cannot recognize every high-impact control.
- [The recipe reader](../src/agent/recipes.py) accepts small local Markdown files with matching names. No recipe text runs as code. A new skill changes the instructions seen by the model while the action API stays fixed.
- [Display leases](../scripts/channel.py) coordinate private input and agent operations on the VM as well as the local client. A private viewer suspends cooperating MCP sessions. It cannot protect against an administrator, another program with the VM key or a compromised agent with host shell access.
- [The viewer](../src/viewer.cpp) uses a worker and an in-memory frame stream. [Capture](../scripts/display.py) takes the QMP lock just for a frame dump into private RAM-backed storage. PNG encoding occurs after releasing the management connection. Identical frames need no image transfer. MCP screenshots always request fresh pixels.

## Named devices and observations

The [device controller](../scripts/device.py) resolves a local name to independent state and a unique loopback port before starting the client. The [checkpoint manager](../scripts/snapshots.py) uses a private QMP socket on the outer VM for live checkpoints and QEMU image tools only for a stopped disk. A host lock excludes cooperating viewers and active MCP calls. The guest still needs to render native iOS graphics for headless automation. Only frame capture, transfer and the SDL window are demand-driven.

The [semantic observer](../src/agent/semantic.py) fingerprints a verified bundle, process and ordered controls. It compares the last observation in memory, excludes geometry and masks secure controls. [Recordings](../src/agent/workflow.py) bind before and after states independently of process IDs to allow a fresh app process. Each replay step also checks the current process-specific state ID. A local key authenticates the saved selectors and screen fingerprints. See [device operations](DEVICES.md) and the [benchmark protocol](BENCHMARKS.md).

## Native session and Store diagnostics

The [session runner](../tests/session_lab.py) uses a fresh MCP client for each operation and limits it to [SessionCheck](../examples/SessionCheck.m). The app exchanges a single-use test grant for a session over HTTPS. It pins the certificate of a [test service](../tests/session_service.py) on the Ubuntu VM's loopback interface and writes the session to a device-only iOS Keychain item. The agent sees the visit count. The session secret stays out of MCP.

The service stores a digest of the Ubuntu boot ID at login. A cold-start check requires a different boot, an inactive app and a new authenticated visit. A service restart alone cannot pass. Revocation succeeds only when the service rejects the same session and the app confirms Keychain deletion. A [saved UI cue](DEVICES.md#reuse-a-native-session) checks only a label.

The [StorePage sample](../examples/StorePage.m) separately presents a StoreKit sheet, a recommendation or a native App Clip link. The operator selects identifiers at build time. The sample provides no Apple Account credentials or launch authorization. See [Store observations](SETUP.md#open-a-native-storekit-recommendation).

## Graphics and power

The upstream graphics path translates the guest's paravirtual graphics work through reims-vgpu and metal2vulkan to Vulkan. [The software-renderer build](../scripts/renderer) selects a private Mesa lavapipe driver and maps a two-sample request to four samples when the driver lacks two-sample support. This approximation can change memory use and antialiasing.

[The battery model](../src/qemu/vios-battery.c) is a QEMU VirtIO PCI device for the guest's existing power-source driver. It exposes one event queue with a fixed 100% charge. A power notification at startup and one after unlock keep the charge and external-power state in sync. The build tests the PCI registration and management query on a paused machine with no disk. No host battery access or status-bar drawing is required.

The native benchmark uses [MetalTiming.mm](../examples/MetalTiming.mm), an offscreen 860 × 1864 texture and 48 measured frames after eight warm-up frames. The reference guest returned identical pixel checksums for the completed runs.

| Software rendering | Median of frame medians | Notes |
| --- | ---: | --- |
| Two threads | 12.60 ms | Reference |
| Four threads, warm | 8.03 ms | Three runs on the first boot |
| Four threads, second warm trial | 8.65 ms | Three runs with virtual USB paired |
| Four threads, shortly after unlock | 12.08 ms | High startup contention |

Some four-thread runs had 95th-percentile frame times above 40 ms. These were separate boots with changing background activity. Two threads remain the default. Use the commands in [Setup](SETUP.md#diagnostics) to measure a new host.

## Optional console profile

The graphical phone is separate from the matched iPhone17,1 console experiment. The latter uses [darwin-vm](https://github.com/jprx/darwin-vm) and its pinned QEMU fork with a disposable restore image. It has no Home Screen or MCP workflow. On Apple silicon with Xcode, Homebrew Python 3.12, glib, pixman and APFS, set `VIRT_IOS_RESTORE_URL` to an authorized iPhone17,1 27.2.1 build 24B156 IPSW URL and run `make prepare`, `./virt-ios board` and `make probe`. The tracked firmware file contains expected checksums only. Images, mount points and logs remain in ignored storage. Use `./virt-ios console` only for this profile.

For the corresponding Linux console experiment, first prepare the Mac profile and the project VM. Run `scripts/check-linux`, `scripts/linux-board` and `scripts/test-linux-board`. These optional steps transfer locally prepared data only to the private Ubuntu VM. Never distribute that VM or those files.
