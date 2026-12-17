# Persistent phones and checkpoints

Each phone gets its own Ubuntu VM, iOS disk, SSH key, host fingerprint, loopback port, device locks, workflow files and session cues. Start a profile once, then reuse its name. The name `default` selects the original installation in `.work/linux`. Named phones use `.work/phones/NAME`. Keep those directories private. Choose non-identifying lowercase names with digits and hyphens.

## Start two independent phones

```sh
./quickstart --device lab --headless
./quickstart --device demo --headless
./virt-ios device list
./virt-ios device lab status
./virt-ios device demo view
```

Provision each phone once, in sequence, to avoid concurrent host dependency changes. They can stay up together. Each running phone reserves 32 GiB of RAM and eight vCPUs. Each new installation needs at least 110 GiB of free space and its disk can grow to 150 GiB before checkpoints. Allow additional room for the host and snapshots.

Configure independent MCP servers. Each process has a fixed target. An agent cannot switch devices inside a tool call. Replace the absolute path in this example.

```json
{
  "mcpServers": {
    "lab": {
      "command": "/absolute/path/to/Virt-IOS/scripts/mcp-server",
      "args": ["--device", "lab"],
      "env": {"VIRT_IOS_APPS": "org.vios.Touch"}
    },
    "demo": {
      "command": "/absolute/path/to/Virt-IOS/scripts/mcp-server",
      "args": ["--device", "demo"],
      "env": {"VIRT_IOS_APPS": "com.apple.Preferences", "VIRT_IOS_READ_ONLY": "1"}
    }
  }
}
```

`./virt-ios device lab client` accepts the same JSON lines as `scripts/mcp-client`. Use `./virt-ios device lab install build/Touch.ipa` for the sample. The `phone` subcommands take the same arguments as on the default phone.

## Reuse a native session

1. Use an authorized test account on an app that already runs in the guest. Open `./virt-ios device lab view --private`, complete sign-in yourself and leave a non-sensitive signed-in screen open. Close the viewer.
2. Optionally run `./virt-ios device lab phone session-bind BUNDLE`. At the hidden terminal prompt enter an exact, unique, non-secret accessibility label specific to that signed-in view. Never supply credentials, names or account identifiers. The host stores a random salt and a keyed digest locally. Binding refuses to overwrite an existing cue.
3. Close all viewers and use `./virt-ios device lab down` for a graceful shutdown. Wait for completion. A failed shutdown needs manual inspection. Later use `./virt-ios device lab up`. It reuses the same disk and starts without a viewer.
4. Launch the app and navigate back to the same screen. Run `./virt-ios device lab phone session-check BUNDLE`. A match is evidence that the label is visible. Only the app and its service can confirm an authenticated session. If the service expired the session or the screen changed, inspect privately.

No credentials move between devices. A new phone starts with a separate identity and storage. Sign-in, persistence and account revocation remain specific to the app and service.

## Prove a session survived a cold boot

Use a disposable named phone on a Mac with Xcode. This experiment tests the native [SessionCheck app](../examples/SessionCheck.m) and a [private HTTPS service](../tests/session_service.py) that runs on the Ubuntu VM's loopback interface. It requires no Apple or third-party account. The app uses a one-time test grant, pins the service certificate and stores its session only in its own iOS Keychain group. MCP reads the app's result and the test runner independently checks the service counters.

Provision the phone with `./quickstart --device lab --headless` if needed. Make sure the Home Screen is unlocked, the clocks are aligned and no other agent is driving the phone. Run the commands from the project root. Use the same profile throughout.

Start the service in one terminal and wait for the ready message.

```sh
python3 tests/session_lab.py lab init
```

In a second terminal, install the app. The installer builds a private IPA in temporary storage and launches it.

```sh
.work/mcp/bin/python tests/session_lab.py lab install
```

If iOS requests local network access, inspect the prompt in the private viewer. Close the viewer before the login test.

```sh
.work/mcp/bin/python tests/session_lab.py lab login
```

Wait for `"verified": true` and `"checks": 1`. Stop the service, wait for the first terminal to return to its prompt, then shut down and restart the entire named VM.

```sh
python3 tests/session_lab.py lab stop
./virt-ios device lab down
./virt-ios device lab up
./virt-ios device lab phone clock-status
```

After boot, correct any clock drift with `./virt-ios device lab phone sync-clock`. Leave SessionCheck closed. Restart the existing service in the first terminal and wait for the ready message.

```sh
python3 tests/session_lab.py lab serve
```

In the second terminal, verify the session, revoke it on the server, then verify rejection.

```sh
.work/mcp/bin/python tests/session_lab.py lab resume
python3 tests/session_lab.py lab revoke
.work/mcp/bin/python tests/session_lab.py lab denied
python3 tests/session_lab.py lab stop
```

| Operation | Expected evidence |
| --- | --- |
| `login` | Grant consumed, Keychain write successful, authenticated visit 1 |
| `resume` | Different Ubuntu boot, launch through a new MCP connection without login, authenticated visit 2 |
| `denied` | Same session rejected with HTTP 401, Keychain deletion confirmed, two successes and one rejection |

If an operation times out, inspect `python3 tests/session_lab.py lab status` and the private viewer before attempting more input. The service allows one enrollment per disposable installation and expires six hours after initialization. The app and service keep test data on that VM. Never distribute the IPA, state directory or a checkpoint. The result demonstrates cold-start persistence for this app only. The service state rolls back with its VM, so the experiment cannot establish how an external service handles a snapshot restore.

## Save and restore

Use disposable test data. Close viewers, stop active tools and disconnect agents before a rollback. Finish or reconcile any pending transaction first. Never roll back an in-flight request. A remote service can retain every action even when the phone returns to a previous state.

```sh
./virt-ios device lab snapshot clean
./virt-ios device lab snapshots
./virt-ios device lab rollback clean --confirm
```

A running VM uses its private QEMU monitor to save memory, virtual devices and the writable disk. A stopped VM uses an internal qcow2 disk checkpoint. Restore a live checkpoint on the same running VM configuration and a disk checkpoint while stopped. Keep the QEMU version, host architecture, disk chain, firmware and hardware settings unchanged. Use a fresh VM start through this release for live support. Existing VMs started without its monitor support disk checkpoints after shutdown.

Even saving a live checkpoint can leave both guest clocks behind by the duration of the pause. Run `./virt-ios device lab phone clock-status` after saving and after restoring. If the clocks have drifted, run `./virt-ios device lab phone sync-clock` and check the result before network or sign-in tests. The helper leaves manually configured iOS time alone.

The rollback first saves a `before-…` recovery point. It refuses missing names, duplicate names, incompatible modes or an unverified recovery point. An external marker blocks host MCP input after rollback, even if the guest was rewound. Start the phone if necessary, check the clocks, inspect it privately, verify external outcomes independently and reconnect agents with fresh observations. When satisfied run the following.

```sh
./virt-ios device lab phone clock-status
./virt-ios device lab view --private
./virt-ios device lab acknowledge --confirm
```

Acknowledging a rollback leaves the guest's transaction guard intact. The marker covers the host MCP process. It cannot constrain direct SSH, manual input or software already inside the saved VM.

Memory capture pauses the guest and takes time proportional to the data saved. Reserve at least 35 GiB free per live checkpoint and space for later disk changes. A rollback also needs space for its recovery point. Checkpoints stay inside the same qcow2 file. Protect it like a live session. Loss of that file also loses its checkpoints. See the [QEMU image guide](https://www.qemu.org/docs/master/tools/qemu-img.html) before operating on a stopped disk. Never open an active disk with a second writer.
