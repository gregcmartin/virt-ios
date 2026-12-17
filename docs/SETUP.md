# Setup and recovery

## One command

Run from a writable checkout on Apple silicon macOS or a Debian-family Linux desktop with KVM. On macOS install [Homebrew](https://brew.sh/) and the Command Line Tools first. If launching from Finder, use the included `Virt-IOS.command`. The Linux launcher is `Virt-IOS.sh`. Terminal users can always run the following.

```sh
./quickstart
```

The launcher installs missing client packages with Homebrew or apt. Linux uses sudo for missing packages. The guest build runs inside an Ubuntu 26.04 VM with its own development tools, kernel modules, virtual USB host controller and network access. No physical USB passthrough or shared host directory is configured. Allow 32 GiB for this VM, 8 vCPUs and at least 110 GiB free disk space. The sparse disk can grow to 150 GiB. A reliable unmetered connection and several hours may be needed. Keep the computer awake.

The full command retrieves the pinned cloud image and upstream projects, then invokes the upstream creation pipeline. That pipeline downloads Apple restore material and prepares a modified research guest on your own computer. Review [upstream setup](https://github.com/YahiaAngelo/vphone-linux/blob/main/docs/CREATE-ON-LINUX.md) and the software terms applicable to your environment before proceeding. The source archive contains no firmware. Setup neither requests an Apple Account nor imports another phone's data.

| Command | Effect |
| --- | --- |
| `./quickstart --check` | Inspect the local platform and tools, with no installation. |
| `./quickstart --client-only` | Build the CLI, viewer and stdio server. Run offline tests without creating a VM. |
| `./quickstart --vm-only` | Also boot the Ubuntu VM and wait for cloud-init. No iOS restore. |
| `./quickstart --headless` | Provision without installing desktop viewer dependencies. Build the viewer on first use. |
| `./quickstart` | Reuse a completed guest or provision a new one and show its display. |

The QEMU VM listens for SSH only on loopback port 49381. To change the port for a new installation, set `VIRT_IOS_PORT` consistently for the launcher, CLI and MCP client. For a dedicated private storage location set `VIRT_IOS_STATE` to a writable absolute path. Keep the VM disk, base image, host fingerprint and private key together. The default directory is `.work/linux`. Do not point this at another user's setup.

See [persistent phones and checkpoints](DEVICES.md) for named installations, isolated MCP clients, private sessions and rollback. Each named installation uses its own `setup.log`.

## Watch a long installation

Quickstart shows elapsed minutes and major phase changes. While the restore job is active it repeats the current phase about every five minutes. For a named phone use `./virt-ios device lab status` and look in `.work/phones/lab/setup.log`.

```sh
tail -f .work/linux/setup.log
./virt-ios phone status
```

The second command becomes available when the build tree exists in Ubuntu. The first restore writes detailed logs inside Ubuntu. Treat these as private. If a build stops before guest creation, rerun the launcher. An interrupted restore can leave a partial virtual disk. Check for a running job and inspect the logs before retrying.

The last completed step stays at `cfw` throughout first boot. Once guest services respond, the status command reports separate migration and Setup Assistant flags. A missing reply can occur under load. Wait for `booted`, an idle lifecycle job and a responsive service before using the phone. A motionless progress bar alone does not establish that migration has failed.

Applying the display scale may require an automatic restart. The installer waits up to two minutes for the previous process to release shared memory. If this fails, inspect `df -h /dev/shm` inside the project Ubuntu VM. The default guest needs 8 GiB free there. On resume the installer waits for the main display to report valid geometry before accepting an unchanged scale.

```sh
scripts/linux-host ssh 'tail -20 ~/lifecycle.log; tail -20 ~/create.log'
```

If the creator exited and the virtual disk can be rewritten, `./quickstart --resume` resumes the upstream workflow. A live creation lock rejects another job. Never run it on a guest with data you need to preserve. When a pinned download fails, verify availability and release hashes. Do not disable integrity checks.

## Everyday use

```sh
./virt-ios phone status
./virt-ios phone battery
./virt-ios phone clock-status
./virt-ios view
```

Click to tap and drag to swipe. Escape goes Home. After host sleep, the Linux clock and iOS clock can lag. The clock check is read-only. Run `./virt-ios phone sync-clock` from the outer host to correct a verified lag. The helper preserves manual iOS clock settings.

For graceful shutdown, close the viewer, run `./virt-ios phone stop` and verify that the display socket disappears. Then use `scripts/linux-host down`. A shutdown can stall even after guest services exit. If the stop times out, inspect the virtual disk and guest logs locally before intervening. Never launch a second emulator against a running disk. On the next start use `./quickstart` or `scripts/linux-host up` followed by `./virt-ios phone start` after SSH is ready.

## Install a developer-built app

On a Mac with Xcode and the iPhoneOS SDK, build the sample locally. On Linux supply a compatible authorized ARM64 iPhoneOS IPA. The installer verifies the platform and embedded binaries and refuses Store-encrypted code.

```sh
make app
./virt-ios inspect build/Touch.ipa
./virt-ios install build/Touch.ipa
./virt-ios phone launch org.vios.Touch
make test-live
```

The live test expects the sample to be in front. It sends one tap and checks the counter and two distinct frames. The sample never contacts an external service.

## Optional virtual USB

Only the project Ubuntu VM talks to the native installation service. Start with a stopped iOS guest after normal provisioning.

```sh
scripts/virtual-usb setup
./virt-ios phone start-usb
scripts/virtual-usb connect
scripts/virtual-usb status
```

Wait for startup to finish before discovery. The client checks that every USB device belongs to the virtual controller and that the chip ID matches. Discovery is asynchronous. If trust is missing, use `scripts/virtual-usb pair` and approve the prompt inside the emulator, then verify status again. An outer VM reboot can stop the upstream virtual USB helpers. Follow the [USB/IP guide](https://github.com/YahiaAngelo/vphone-linux/blob/main/docs/CREATE-ON-LINUX.md) inside Ubuntu to restart them. Never use the host phone.

For an authorized, original Store IPA use `./virt-ios phone store-install /path/to/app.ipa` only if the app is absent. This operator-only route validates the bundle, archive digest, metadata, pairing and post-install registration. It cannot grant launch authorization. Keep IPA files, receipts and account information outside the source tree. The MCP server exposes no installation or account tools.

## Diagnostics

- `make test-battery` requires both 100% charge and the native full state. `make battery` rebuilds the device in an existing prepared VM. Changes take effect at the next boot.
- `make bench-viewer` exercises the frame protocol with a synthetic display. `make bench-reads` uses live guest service queries. `make bench-renderer` compares host Vulkan workloads inside the arm64 VM.
- `make bench-metal` and `make test-store-network` require Xcode. They build short-lived diagnostic executables for the guest. The network probe checks DNS and TLS handshakes for [seven Apple endpoints](../scripts/store_network.py) without submitting account data. All seven passed on both test phones while Apple sign-in was still required.
- For a stopped guest, `VIOS_RENDER_THREADS=4 ./virt-ios phone start` selects four software-renderer threads for one boot. Try 2, 3, 4 or 6 and check the active value with `./virt-ios phone status`. The default is two.

## Verify a native launch

Run `./virt-ios phone verify-app BUNDLE` for a native developer build or `./virt-ios phone verify-store BUNDLE` for an already installed Store app. A named profile uses `./virt-ios device lab phone verify-store BUNDLE`. The operator check inspects registration, pending actions and clocks. The Store route also checks the six required services. It sends at most one launch, checks the screen locally for known English system prompts and requires two readable observations in the same verified foreground process.

| Result | Operator response |
| --- | --- |
| `not_installed` | Confirm the bundle ID and supply an authorized build. |
| `check_clocks` or `check_store_services` | Inspect the reported clock offsets or service profile. Use `make test-store-network` for the separate native network probe. |
| `purchase_authorization_required`, `store_sign_in_required` or `system_authorization_prompt` | Stop automated launches. Inspect the system prompt yourself in private mode. Do not send credentials to an agent. |
| `verified_native_ui` | Two readable observations passed. Inspect the actual app session separately. |
| Other or unverified | Stop before any input. Inspect the viewer and service status. |

An app can be registered and appear by name behind an authorization alert. Neither a bundle ID, successful network probe nor the state of the downloader account grants authorization inside iOS. Review [Apple's connection checks](https://support.apple.com/en-us/108093) and the [upstream sign-in issue](https://github.com/Lakr233/vphone-cli/issues/393). If the guest cannot complete authorization, use a publisher-authorized iPhoneOS test build that supports this environment. Keep the original Store package intact.

### Open a native StoreKit recommendation

When the App Store app cannot display a listing, try Apple's [product sheet](https://developer.apple.com/documentation/storekit/skstoreproductviewcontroller) or [recommendation overlay](https://developer.apple.com/documentation/storekit/skoverlay) on a disposable guest. Use a Mac with Xcode to build the helper. Set `ITEM_ID` to the numeric part of the official listing and replace `lab` with your phone name. If the publisher offers a native [App Clip](https://developer.apple.com/documentation/appclip/configuring-the-launch-experience-of-your-app-clip), append `--clip "$CLIP_BUNDLE_ID"` to the build command. Supply the published Clip bundle identifier without the team prefix.

```sh
scripts/build-app --store "$ITEM_ID"
./virt-ios device lab install build/StorePage.ipa
./virt-ios device lab view --private
```

Select **Show recommendation** for a native app card or **Show product** for the full sheet. The helper never presses an acquisition or launch button. Inspect the item before interacting. StoreKit can report success loading a sheet whose contents subsequently show a connection error. The overlay can display **Open** for an installed app even when iOS still requires authorization. Stop at a purchasing-account prompt. Keep Apple credentials out of the terminal and MCP. Close the viewer before resuming checks.

With a Clip configured, select **Request native App Clip**. The helper requests Apple's default Clip link with [universal links only](https://developer.apple.com/documentation/uikit/uiapplication/openexternalurloptionskey/universallinksonly), so an unavailable native route has no browser fallback. A successful callback confirms that iOS accepted the link. Check the foreground app and visible controls before treating it as a launch. A publisher can limit a Clip to a specific task.

The following observations came from the [Uber Eats test](../recipes/uber-eats/SKILL.md) on two iOS 27.0.1 guests. The operator inspected the Store and Clip cards separately from the installed-app launch check. The local prompt classifier recognizes only some English alerts.

| Native action | Result |
| --- | --- |
| Installed Store app, **Open** | System requested the purchasing account |
| Fresh phone, **Get** | System requested an Apple Account in Settings |
| Fresh phone, **Open** on the native Clip card | Separate Apple Account sign-in form appeared before the Clip could run |

[Personal purchases in Apple Configurator](https://support.apple.com/guide/apple-configurator-mac/intro-to-content-distribution-cadeff1b0be8/mac) still require the purchasing account on the device. [Device assignment](https://support.apple.com/guide/deployment/content-distribution-methods-dep7cef2e0ea/web) is a separate organizational licensing route. No enrollment or device assignment has been verified on this guest.

### Virtual USB during a fresh restore

The installer creates private copies of the pinned restore helpers in the Ubuntu VM. It spaces the initial descriptor reads by 100 ms and allows the virtual controller to settle when it changes from recovery to the restore device. If the restore ramdisk reports an initial failure and reboots before disk progress, the launcher terminates its own waiting restore process. It never starts a second restore automatically.

If the last phase is `patch`, inspect the private serial and USB logs under `~/vphone-setup-work/devices/vios/.runs-dfu/` inside Ubuntu. Confirm that the lifecycle job is idle and that the partial guest is disposable before using `--resume`. The upstream restore can rewrite the partially created disk. For a named phone keep the same name, for example `./quickstart --device lab --resume --headless`.
