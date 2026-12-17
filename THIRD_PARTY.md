# Dependencies and attribution

The source archive carries the Virt-IOS client, server, examples, test fixtures and local build adaptations. External projects are fetched during setup. The links below identify their source and the revisions used for the reference environment.

| Component | Source | Role |
| --- | --- | --- |
| vphone-linux | [5c4e0ec](https://github.com/YahiaAngelo/vphone-linux/tree/5c4e0ec33c0189ee10d484d965848b3b9d37e39f) | Linux creation tools and guest launch scripts |
| qemu-vphone | [be35519](https://github.com/YahiaAngelo/qemu-vphone/tree/be35519d2e04bef43d378d251748f8ae108775f5) | QEMU machine model and ARM CPU implementation |
| reims-vgpu | [3b74486](https://github.com/YahiaAngelo/reims-vgpu/tree/3b74486dd6dd876625ac8985e7bb866b682f223a) | Paravirtual graphics backend |
| metal2vulkan | [6adfad1](https://github.com/YahiaAngelo/metal2vulkan/tree/6adfad109541dcfe2a103569eabdfb34bc7c4cf0) | Graphics translation |
| vphone-cli | [2.17.1](https://github.com/Lakr233/vphone-cli/tree/2.17.1) | Firmware tooling and guest service APIs |
| darwin-vm | [edfc194](https://github.com/jprx/darwin-vm/tree/edfc19433da8d04d5927a7b1932acce4034f307c) | Optional matched-board console |
| qemu-sptm | [bad6336](https://github.com/jprx/qemu-sptm/tree/bad6336fb24211f8c4e8e946c259bd5b12417340) | Optional console emulator |
| Ubuntu cloud images | [26.04 release 20261212](https://cloud-images.ubuntu.com/releases/26.04/release-20261212/) | Disposable build VM, checked against SHA-256 before first use |

See [the upstream licensing inventory](https://github.com/YahiaAngelo/vphone-linux/blob/5c4e0ec33c0189ee10d484d965848b3b9d37e39f/docs/LICENSING.md) for the separate terms of the QEMU fork, graphics libraries, firmware tools and ROMs. The local QEMU device retains its GPL-2.0-or-later header and [license text](LICENSE.GPL-2.0). No combined emulator binary is distributed here.

The client builds with SDL2 and libpng. It uses Tesseract for local OCR and the [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk) and [Pillow](https://github.com/python-pillow/Pillow) for agent integration. See [the hashed dependency lock](requirements.txt). These packages, Apple SDKs, Store apps, firmware and the runtime VM are outside the source archive.

## Upstream notice for vphone-linux integration fragments

MIT License

Copyright (c) 2026 Yahia

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

This license covers the files of this repository (the launcher, tools and
documentation). The submodules (qemu, reims-vgpu, metal2vulkan) keep their own
licenses; see docs/LICENSING.md.
