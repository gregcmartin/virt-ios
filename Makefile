CXX ?= c++
CXXFLAGS ?= -O2 -g
.PHONY: all prepare test probe app
all: virt-ios
virt-ios: src/main.cpp src/board.hpp
	$(CXX) $(CXXFLAGS) -std=c++20 -Wall -Wextra -Wpedantic -o $@ src/main.cpp
build/Probe: examples/Probe.mm
	mkdir -p build
	xcrun --sdk iphoneos clang++ -std=c++20 -target arm64-apple-ios18.0 -fobjc-arc -O2 -framework Foundation $< -o $@
prepare:
	./scripts/prepare
probe: virt-ios build/Probe
	./virt-ios probe
test: virt-ios
	.work/mcp/bin/python -m unittest discover -s tests
app:
	./scripts/build-app
.PHONY: viewer
viewer: build/viewer
build/viewer: src/viewer.cpp src/frames.hpp
	mkdir -p build
	$(CXX) $(CXXFLAGS) -std=c++20 -Wall -Wextra -Wpedantic -pthread -o $@ $< $$(pkg-config --cflags --libs sdl2 libpng)
.PHONY: mcp test-mcp
mcp: virt-ios
	@mkdir -p .work
	@if command -v uv >/dev/null; then \
		uv venv --allow-existing --python 3.12 .work/mcp && \
		uv pip sync --python .work/mcp/bin/python --require-hashes requirements.txt; \
	else \
		python3 -m venv .work/mcp && \
		.work/mcp/bin/python -m pip install --require-hashes -r requirements.txt; \
	fi
test-mcp: virt-ios
	.work/mcp/bin/python tests/mcp_smoke.py
ifeq ($(shell uname -s),Darwin)
mcp: build/approve
build/approve: src/approve.mm
	mkdir -p build
	$(CXX) -std=c++20 -fobjc-arc -framework AppKit -o $@ $<
endif
.PHONY: test-live test-workflow
test-workflow: virt-ios
	.work/mcp/bin/python tests/mcp_workflow.py
test-live: virt-ios
	.work/mcp/bin/python tests/mcp_live.py

.PHONY: test-store-network
build/StoreTLS: examples/StoreTLS.m
	mkdir -p build
	xcrun --sdk iphoneos clang -target arm64-apple-ios18.0 -fobjc-arc -O2 -Wall -Wextra -framework Foundation -framework Network $< -o $@
	codesign -fs - $@
	codesign --verify $@
test-store-network: build/StoreTLS
	python3 scripts/store_network.py

.PHONY: bench-viewer
build/bench-frames: tests/bench_frames.cpp src/frames.hpp
	mkdir -p build
	$(CXX) $(CXXFLAGS) -std=c++20 -Wall -Wextra -Wpedantic -Isrc -o $@ $< $$(pkg-config --cflags --libs libpng)
bench-viewer: virt-ios build/bench-frames
	python3 tests/bench_viewer.py

.PHONY: bench-reads
bench-reads:
	python3 tests/bench_reads.py

.PHONY: bench-renderer
bench-renderer:
	scripts/bench-renderer

.PHONY: bench-metal
build/MetalTiming: examples/MetalTiming.mm
	mkdir -p build
	xcrun --sdk iphoneos clang++ -std=c++20 -target arm64-apple-ios18.0 -fobjc-arc -O2 -Wall -Wextra -framework Foundation -framework Metal $< -o $@
	codesign -fs - $@
	codesign --verify $@
bench-metal: build/MetalTiming
	python3 scripts/metal_timing.py

.PHONY: battery test-battery
battery:
	scripts/build-battery
test-battery: virt-ios
	python3 -c 'import json,subprocess,sys; r=json.loads(subprocess.check_output(["./virt-ios","phone","battery"])); print(r); sys.exit(r!={"level_percent":100,"state":"full"})'

.PHONY: check release client
client: viewer mcp
.PHONY: check-headless bench-agent bench-agent-live
check-headless: mcp
	$(MAKE) test test-mcp
check: viewer check-headless
bench-agent:
	.work/mcp/bin/python tests/bench_agent.py
bench-agent-live:
	.work/mcp/bin/python tests/bench_agent.py --live
release:
	python3 release/package.py
