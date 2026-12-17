# Drive the virtual phone

Build the client with `./quickstart --client-only` or use a provisioned checkout. Start [scripts/mcp-server](../scripts/mcp-server) as a local stdio child process. There is no HTTP endpoint. Replace the sample path in [examples/mcp.json](../examples/mcp.json) with the absolute path in your checkout. Use this command to print it.

```sh
printf '%s/scripts/mcp-server\n' "$PWD"
```

The example restricts activity to two native bundles in read-only mode. Set `VIRT_IOS_READ_ONLY` to `0` for input. Omit `VIRT_IOS_APPS` to enable any installed bundle, or supply an exact comma-separated allowlist. An allowlist limits the foreground apps the agent can inspect. System alerts can appear over approved apps. Never treat the allowlist as a sandbox.

## Test without a model

```sh
scripts/mcp-client <<'EOF_REQUESTS'
{"name":"list"}
{"name":"list_recipes"}
{"name":"read_recipe","arguments":{"name":"touch"}}
EOF_REQUESTS
```

With the sample installed on a running guest, send these read and launch requests to a writable session.

```sh
scripts/mcp-client <<'EOF_REQUESTS'
{"name":"list_apps","arguments":{"query":"Touch"}}
{"name":"launch_app","arguments":{"bundle_id":"org.vios.Touch"}}
{"name":"foreground"}
{"name":"read_screen"}
EOF_REQUESTS
```

A launch request can return before the app is ready. Confirm the foreground before acting. If the result is uncertain, collect a new observation. Do not replay an input after a timeout.

### Check authorization before driving an app

Call `app_status` for the target bundle. Registration means iOS knows about the app. A verified foreground means the target process is active. Neither proves the service has authenticated the user. Treat `authorization: unknown` as inconclusive. If an Apple Account prompt, a Store card or an account recovery screen covers the app, stop input and return control to the operator. Never enter credentials through MCP.

Use the [native launch check](SETUP.md#verify-a-native-launch) for an installed app. To test session persistence without a real account, use [SessionCheck](DEVICES.md#prove-a-session-survived-a-cold-boot). It compares the native UI with a private server's count of authenticated requests.

## Interface

| Tools | Use |
| --- | --- |
| `list_recipes`, `read_recipe` | Discover trusted local instructions without accessing a guest. |
| `phone_status`, `device_status` | Inspect guest health, charge and any unresolved action. |
| `list_apps`, `launch_app`, `foreground`, `app_status` | Filter by query or category and page with offset and limit. Launch by exact bundle ID and verify its PID. |
| `ui_state`, `read_screen`, `read_text`, `screenshot`, `wait_for_label` | Inspect accessibility elements, OCR, pixels or visible text. An explicit accessibility query failure can return local OCR with `tree=null`. |
| `tap_label`, `tap`, `swipe` | Prefer one unique label. Coordinate gestures require a fresh `layout_id` from local OCR, normalized coordinates from 0 to 1 and the expected bundle. |
| `type_text`, `key`, `home` | Enter non-secret text, send one keyboard key or return Home. |
| `record_workflow`, `finish_workflow`, `replay_step` | Opt in to verified local demonstrations of label navigation. |
| `review_action`, `confirm_action` | Review a visible button and ask for local approval of one attempt. |

## Add a skill

Create `recipes/<name>/SKILL.md` with the two header fields in this order. Use a lowercase name of at most 48 letters, digits and hyphens, starting with a letter. Keep the file under 32 KiB. No symlinks.

```markdown
---
name: example
description: Check one label in a native sample.
---
Find the installed bundle with list_apps. Launch it and verify the foreground.
Read the visible controls. Report whether the expected label appeared.
```

The server reads the catalog on demand. MCP clients can also use the resource `virt-ios://recipes/example` or the `follow_recipe` prompt. Recipes guide the model. They cannot register code or override permissions. Review them before use.

## Human approval

For a consequential action, use `review_action` with a bundle ID, exact final button label, human-readable summary and a nonempty list of distinct expected visible lines. A line combines the element's label and value separated by one space. Each must appear once. The server binds the view and process for up to 180 seconds. Call `confirm_action` once in the same stdio session. A local human must inspect the virtual display and approve in the host dialog. Headless approval fails closed when a dialog is unavailable.

A successful response reports a single input attempt. Check the receipt or resulting state through read tools. The guest-side marker blocks further actions even if the agent restarts. If the result is unclear, inspect it manually in a private viewer. Only after independently verifying the outcome may the operator clear the empty marker directory with this local command.

```sh
scripts/linux-host ssh 'rmdir "$HOME/vphone-setup-work/devices/vios/checkout.pending"'
```

The marker name is retained for compatibility. No MCP tool can clear it. English risky-action detection is incomplete, especially for icons, hidden menus, translations and custom controls. Use read-only mode for observation, separate test accounts and human oversight.

## Observe changes

Call `ui_state(bundle_id=...)` for a compact indexed control list. On the next call pass the last `state_id` as `since`. If `full` is true, discard all earlier rows. Otherwise drop `removed` indices and replace entries in `changed` by index. A process switch or unknown base forces a full result. The server holds a single observation per stdio session. Bounds are omitted, and secure controls become placeholders. The normal screen reader and screenshots can still contain private information.

Use `tap_label(bundle_id=..., label=..., state_id=...)` to require the same visible semantic state at input time. A changed label, value, control state, order or PID makes that input stale. Geometry-only movement does not change the semantic ID. Coordinate input still requires the separate pixel-based `layout_id` from local OCR. All state checks can race a last-moment UI change. Verify results.

## Teach a sequence by demonstration

Start with Touch on screen at zero. At the terminal select the control number beside “Test touch”. The recorder waits for the transition. Type `save` at the next prompt. Reset the sample by closing and relaunching it before playing the same trace.

```sh
scripts/mcp-client --teach counter org.vios.Touch
scripts/mcp-client --play counter org.vios.Touch
```

For a named phone use `./virt-ios device lab client --teach counter org.vios.Touch`. These explicit terminal commands enable recording or replay only in their own MCP child. External clients require the operator to set `VIRT_IOS_WORKFLOWS=1` before startup. Keep the app scope narrow.

1. Call `record_workflow(name, bundle_id)`. Use a new lowercase name. Demonstrate up to 32 exact unique `tap_label` actions on the same app. Each must produce a stable, different screen.
2. Call `finish_workflow(save=true)` to save a verified sequence. The default discards it. No coordinates, keystrokes, text inputs, private authentication, app launches or reviewed commitments can be recorded.
3. Start at the same visible state. For each zero-based step, obtain a fresh `ui_state` and call `replay_step(name, bundle_id, state_id, step)` once. Advance only after verification. Never replay an uncertain action. If a button, price or other semantic detail changed, inspect the live UI instead.

Recordings are separate from recipes. They store the bundle, selector digests, keyed pre- and post-state fingerprints and an integrity tag under the private device directory. They contain no raw screen text, images or typed input. Named recordings reveal which app was used. Keep the recording and its key private. An administrator with access to both can tamper with them. The checks cannot identify every sensitive control, so reserve replay for low-risk test flows.
