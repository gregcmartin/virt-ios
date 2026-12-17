# Source release checklist

1. Verify that the MIT license for original material, the QEMU device's GPL header and license text, and the third-party notices match the files being distributed. Confirm the intended repository name and security reporting channel.
2. Use a fresh source checkout. Never copy a working VM, Git history, credential store, app archive, account state, SDK or model weights. Check new files against `release/files.txt`. Review each addition before editing this sorted manifest. Do not generate a new manifest from a running checkout.
3. Build and test on macOS and Linux. The offline suite uses synthetic data. Live tests belong on a disposable, authorized guest. Record exactly which platforms and installer phases were exercised.
4. Run the checks below. The packager compares the source manifest with the Git index when available. The only separate documentation asset is `docs/images/iphone-home.png`. Its reviewed SHA-256 is pinned in `release/package.py`. Verify the pixels and metadata under the [security checklist](../SECURITY.md) before approving any replacement. Keep the image out of `release/files.txt`. The packager reads working-tree bytes, so inspect unstaged changes too.
5. Extract the ZIP in a new directory, verify its file list and permissions and repeat the build. The ZIP contains only the named UTF-8 files with fixed timestamps and generic permissions. It omits Git metadata and host ownership fields. Publish only after review and explicit authorization.

```sh
git diff --check
git diff --cached --check
git status --short
make check
uvx pip-audit --disable-pip --require-hashes -r requirements.txt
python3 release/package.py --check
make release
unzip -t build/Virt-IOS-source.zip
shasum -a 256 build/Virt-IOS-source.zip
```

Use a new temporary directory for the independent scan.

```sh
review=$(mktemp -d)
unzip -q build/Virt-IOS-source.zip -d "$review"
gitleaks dir "$review/Virt-IOS" --redact --no-banner
(cd "$review/Virt-IOS" && ./quickstart --client-only)
```

To update the Python environment, review changes to `requirements.in.txt`, then run the following command and inspect the entire diff before accepting it.

```sh
uv pip compile --python 3.12 --universal --no-header --no-emit-index-url --generate-hashes requirements.in.txt -o requirements.txt
```
