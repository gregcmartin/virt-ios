# Security and privacy

Use a disposable research environment, a separate test identity and data you can afford to lose. The research guest runs modified system software with a privileged management daemon. Do not put personal device backups, banking credentials, recovery keys or real payment details in it.

## Trust boundaries

- The MCP server talks over local stdio. Only enable it for clients you trust. A cloud-backed model may receive screen text, screenshots, prompts and tool outputs. Inspect the client's logging and retention settings.
- A visible page can contain misleading instructions. Treat app content and third-party recipes as untrusted. Review each recipe before placing it in the checkout.
- Set `VIRT_IOS_READ_ONLY=1` for observation. Set `VIRT_IOS_APPS` to the bundles required for the task. The default server permits input to any verified native bundle. Screen overlays, custom controls, localization and timing can defeat label rules. Do not give an unattended agent purchasing authority.
- The approval prompt requires a human at the host. Review the emulated screen independently and decline any discrepancy. Use the [pending-action procedure](docs/AGENT.md#human-approval) after any uncertain outcome.
- Use `./virt-ios view --private` before manual input. This pauses cooperating display tools. Other programs with local filesystem, shell, SSH or QMP access can still reach the guest. Do not expose the SSH port, management socket or guest services to other machines.
- The setup scripts use third-party installers in the disposable VM. Review upstream revisions and release sources before changing them. A locked Python environment covers only the client. Upstream build tools and OS package feeds have their own update policies.

## Persistent devices

Memory checkpoints can contain active login tokens, clipboard contents and private input. Keep the entire state directory on private, access-controlled storage. The local QEMU monitor is privileged. Never forward its socket or share a live disk. Rollback cannot undo external effects. Verify the remote outcome independently before enabling input again. Never replay workflows on sensitive accounts or use a restored screen as proof of a new transaction.

The optional [SessionCheck experiment](docs/DEVICES.md#prove-a-session-survived-a-cold-boot) uses a synthetic account. Its locally generated IPA contains a one-time enrollment grant. Its HTTPS service keeps a private TLS key and session digests inside the Ubuntu VM. Keep these artifacts private even after revocation. Restoring a checkpoint can rewind both the test service and its client.

## What may never enter a public release

Do not publish guest disks, firmware, extracted frameworks, signed builds, device identifiers, IPA archives, certificates, private keys, provisioning records, account information, receipts, private screen captures, logs or agent histories. Keep `.work`, `build` and any external runtime directory private. Use only the reviewed source archive for sharing. Avoid copying the whole checkout after running setup.

The public README uses one reviewed Home Screen capture from a disposable guest. The source archive excludes the image. Check any proposed replacement at full resolution for notifications, widget content, locations, account details and personal identifiers. Inspect file metadata separately. Keep all other captures private.

Report a security problem privately to the maintainer through the repository's private reporting channel when enabled. Share versions and a minimal synthetic reproduction. Omit guest contents, personal details, credentials and raw logs.
