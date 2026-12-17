# Virt-IOS

**Run a virtual iPhone locally. Give an agent the same screen you can see.**

Virt-IOS brings a graphical iOS research guest, a desktop viewer and a local [Model Context Protocol](https://modelcontextprotocol.io/) server together on macOS and Linux. An agent can discover installed apps, launch a bundle, inspect native controls, read pixels and send input. Add a Markdown recipe to guide an agent, or demonstrate a sequence of native controls and replay it from the same screen.

The reference system runs **iOS 27.0.1** on a research board inside an isolated Ubuntu VM. A physical iPhone, cloud device farm and bundled AI model are unnecessary. The repo contains source and build instructions. Everything needed to reconstruct the guest is fetched or supplied separately on the operator's machine.

<p align="center">
  <a href="https://github.com/gregcmartin/virt-ios/blob/main/docs/images/iphone-home.png">
    <img src="https://raw.githubusercontent.com/gregcmartin/virt-ios/main/docs/images/iphone-home.png" width="240" alt="The iPhone Home Screen running in Virt-IOS on Apple silicon">
  </a>
  <br>
  <sub>iOS 27.0.1 running locally in Virt-IOS · Select the screenshot for the full 860 × 1864 view.</sub>
</p>

### Native app compatibility

| What you can test | What we observed on iOS 27.0.1 |
| --- | --- |
| [Native controls](docs/BENCHMARKS.md) | An MCP client read Settings, drove a UIKit counter and rejected stale taps. |
| [Session persistence](docs/DEVICES.md#prove-a-session-survived-a-cold-boot) | SessionCheck signed in once to a private test service. After a full VM restart it used its iOS Keychain session for a second authenticated request. The service rejected the next request after revocation. |
| [App Store authorization](docs/SETUP.md#open-a-native-storekit-recommendation) | **Blocked on the test guests.** StoreKit displayed the Uber Eats listing. The installed app, a fresh download request and the App Clip all required Apple sign-in. Uber Eats login and checkout remain unverified. |

## Start here

On Apple silicon, open **Virt-IOS.command** in Finder. On Linux with KVM, run **Virt-IOS.sh**. Both launchers run the same command from the project root.

```sh
./quickstart
```

The first run installs missing dependencies, builds the desktop client, runs tests, boots Ubuntu, builds the emulator, provisions iOS and opens the viewer. It needs internet access and can take several hours. The outer VM uses 8 vCPUs, 32 GiB RAM and a sparse 150 GiB disk. Plan for at least 110 GiB of free storage and enough host RAM for the VM plus your desktop. Use only software and firmware you are authorized to run. Read [setup and recovery](docs/SETUP.md) before starting a restore.

| Host | Prerequisites | Verification |
| --- | --- | --- |
| Apple silicon macOS | Homebrew, Command Line Tools, HVF | Fresh Ubuntu boot, C++ builds, MCP and live iOS controls tested. Building the native iPhoneOS samples requires Xcode and the iPhoneOS SDK. |
| Ubuntu or Debian on arm64 or x86-64 | Python 3.10+, apt, sudo, KVM access for full setup | Client, viewer and MCP tested on Ubuntu 26.04 arm64. Physical Linux KVM launch and x86-64 remain unverified. |

Want to try just the agent interface first? No firmware is needed for these checks.

```sh
./quickstart --client-only
printf '%s\n' '{"name":"list_recipes"}' | scripts/mcp-client
```

## Give an agent the controls

Configure a trusted MCP client to start the absolute path to [scripts/mcp-server](scripts/mcp-server) over stdio. See [the example configuration](examples/mcp.json). The server runs locally. Your chosen agent may send its observations to a model provider.

Try asking your agent to run the **touch** recipe after installing the [sample](examples/Touch.mm). It reads the counter, taps once and verifies that the same process reports exactly one increment. The same tools can open Settings and inspect an option. [The agent guide](docs/AGENT.md) covers all 24 tools, private input and one-time approvals.

```sh
./virt-ios phone status
./virt-ios view
```

Use a dedicated test identity. For manual sign-in, close the normal viewer and run `./virt-ios view --private`. The private viewer blocks cooperating MCP clients from inspecting or driving the screen. Close it to resume agent control. Review the [security limits](SECURITY.md) before entering any credentials.

### Choose a workflow

| Recipe | Intended task |
| --- | --- |
| [Settings](recipes/settings/SKILL.md) | Locate and report a preference without changing it. |
| [Uber Eats](recipes/uber-eats/SKILL.md) and [DoorDash](recipes/doordash/SKILL.md) | Compare menus, inspect cart details and request review before submitting an order. |
| [Amazon Shopping](recipes/amazon/SKILL.md) | Match variants and sellers, compare offers and verify a checkout total. |
| [Instagram](recipes/instagram/SKILL.md) | Identify a post or account and prepare a caption or reply. |
| [LinkedIn](recipes/linkedin/SKILL.md) | Research a profile, employer or vacancy and prepare a message or application for review. |
| [Touch](recipes/touch/SKILL.md) | Exercise the included UIKit sample without an account. |

Third-party recipes are experimental instructions. They require an installed, authorized native app. No Store account, login state or app binary is included.

### Run a persistent phone without a desktop window

```sh
./quickstart --device lab --headless
./virt-ios device lab status
./virt-ios device lab snapshot clean
./virt-ios device lab view
```

A second name selects a separate disk and control channel. The viewer builds on demand. See [devices and rollback](docs/DEVICES.md) for storage, private sign-in, multiple agents and recovery. Use checkpoints only with disposable test data. A rollback cannot cancel an order or retract a message.

## What Virt-IOS adds

1. **The agent and the operator share one guest.** Switch between accessibility data and local OCR. Coordinate taps and swipes carry a fingerprint of the observed pixels, app and process. The driver rechecks the screen just before input.
2. **Workflows travel as Markdown.** Each [recipe](recipes) is a small `SKILL.md` exposed as an MCP tool result, resource and prompt. Adding a workflow never requires registering an app-specific tool.
3. **One viewer and control path on both hosts.** A persistent frame worker releases QEMU's management connection before encoding. Unchanged frames require only a length field. On macOS, the software renderer runs inside the Linux guest.
4. **Agents can read just the changes.** `ui_state` returns a full observation first, then changed and removed controls. Supply its state ID to `tap_label` to reject an action after the app changes.
5. **Demonstrations are checked at every step.** [Teach a workflow](docs/AGENT.md#teach-a-sequence-by-demonstration) with exact native labels. Replay verifies both the starting screen and the resulting state. Recordings stay on the operator’s machine.
6. **Sensitive actions have a separate review path.** The operator sees the requested action and the visible guest data in a local dialog. The server rechecks the view, consumes the approval once and records a pending attempt before input. Detection is heuristic. Keep sensitive accounts out of unattended tests.

### How this fits existing work

| Project | What it supplies | Where Virt-IOS fits |
| --- | --- | --- |
| [vphone-cli](https://github.com/Lakr233/vphone-cli) | A virtual iPhone on Apple silicon using Virtualization.framework, guest tooling and an automation API. | Uses its guest services through the Linux port. Adds a portable MCP client surface, screen checks and recipe discovery. |
| [vphone-linux](https://github.com/YahiaAngelo/vphone-linux) | The Linux iOS provisioning pipeline, QEMU research board and graphics translation path. | Pins and builds this runtime inside Ubuntu, adapts the renderer and adds a shared viewer and agent interface. |
| [vphone-mcp](https://github.com/pluginslab/vphone-mcp) | Already exposes virtual iPhone screenshots and gestures over MCP. | Adds state-bound label taps, per-phone workflow recordings and verified replay. |
| [Mobile MCP](https://github.com/mobile-next/mobile-mcp) | Cross-platform control of real devices, emulators and simulators, including Apple's iOS Simulator. | Focuses on the locally provisioned iPhoneOS research guest. All input targets its virtual hardware or guest services. |
| [darwin-vm](https://github.com/jprx/darwin-vm) | QEMU experiments with Apple kernels and hardware models. | Provides the separate, optional [console profile](docs/ARCHITECTURE.md#optional-console-profile) for matched-board experiments. |

Virt-IOS builds on these projects. The CPU model, Linux port, guest daemon and graphics translators are upstream work. See [dependencies and attribution](THIRD_PARTY.md) and [architecture](docs/ARCHITECTURE.md) for source pins and implementation boundaries.

## Additional test results

- The [native benchmark](docs/BENCHMARKS.md) verified three UIKit increments and refused three stale actions. Recording and replay each advanced the counter once across separate app and MCP processes. Settings returned native accessibility elements.
- Two virtual iPhones ran concurrently on Apple silicon. Separate MCP servers read both screens. One tap advanced only the target counter. A live checkpoint took 10.9 seconds and rollback took 23.2 seconds including a recovery checkpoint. The target returned to zero and required operator review before further agent input.
- Four rendering threads reduced median offscreen Metal frame time by 31–36% in two warm runs compared with a two-thread baseline. Startup and slow frames varied considerably. Application throughput still needs measurement.
- A second iOS installation reached the Home Screen, installed the public Touch sample and verified its native UI. This run used cached downloads and manual resumes during installer development. An uninterrupted restore from the final archive still needs verification.

## Develop and release

Run `make check` for offline builds and tests. The [release checklist](docs/RELEASE.md) explains the source manifest and archive verification. Read [SECURITY.md](SECURITY.md) before connecting an agent to an account.

Independent research project. Apple, iOS and iPhone are trademarks of Apple Inc. No affiliation with Apple or the app publishers is implied.

## License

Original Virt-IOS code and documentation use the [MIT License](LICENSE). The QEMU device retains [GPL-2.0-or-later](LICENSE.GPL-2.0). See [third-party notices](THIRD_PARTY.md) for upstream licenses and attribution.
