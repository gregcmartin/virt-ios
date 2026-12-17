---
name: settings
description: Find a preference in the native Settings app without changing it.
---
# Inspect a setting

Check `device_status` for a pending action. Stay in the emulated native app. Find `com.apple.Preferences` with `list_apps` and use `launch_app` once. Use `foreground` to verify the actual app. Read the visible controls with `ui_state` or `read_screen`. Look for the requested section in the current language. Tap an unambiguous navigation label with `tap_label` and a fresh `state_id`. Confirm the new section heading before continuing. For scrolling, use a fresh local `read_text` layout ID with `swipe`.

Report only the requested setting. Leave switches, account settings, network configuration and permissions unchanged. Never reset, sign out or install a profile. Stop at authentication, account details or any prompt for private information. Use `home` when finished.
