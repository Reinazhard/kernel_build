# Kernel Out-of-tree Module Integration (KOMI)
A modular and extensible build system for modern Android Kernels, designed to separate build mechanism from device-specific configuration. This system handles kernel compilation, Out-of-Tree (OOT) module building, and the assembly of Android partition images (boot, vendor_boot, dtbo, etc.).

## Quick Start

### 1. Setup Environment
Run the following command in your kernel source root to clone the build system and setup symlinks:

```bash
curl -sL https://raw.githubusercontent.com/Reinazhard/komi/main/envsetup.sh | bash
```

This will:
- Clone this repository into `./build-kernel`.
- Create symlinks (`build.sh`, `build.env`, `build_utils.sh`) in your current directory.
- Validate that required AOSP tools are present.

### 2. Configure
Edit `build.env` to match your device requirements, paths, and module lists.

#### Optional: Auto-Generate OOT Module Configurations (DLKM_SOURCES)
If your workspace uses Out-of-Tree (OOT) modules, you can use the OOT source scanner to automatically analyze and generate the `DLKM_SOURCES` array in `build.env`.

Assuming you have initialized your environment with `envsetup.sh`:
```bash
# Run the OOT source scanner and print the topologically sorted array
python3 ./build-kernel/gen_dlkm_sources.py <oot_modules_dir> <modules_list_file>

# (Recommended) Run the OOT source scanner and automatically update build.env
python3 ./build-kernel/gen_dlkm_sources.py <oot_modules_dir> <modules_list_file> --update-env
```

The script automatically:
- **Deduces Platform Codenames dynamically** (zero hardcoding) by recursively parsing Bazel config `.bzl` files (e.g. mapping `DEVICE_NAME` to `annibale.bzl` -> `sun.bzl`), alongside `DEFCONFIG` and `EXTRA_KBUILD_FLAGS` variables from `build.env`.
- **Recursively parses Makefiles & includes** inline, evaluating advanced GNU Make functions (`wildcard`, `filter`, `patsubst`, etc.) during variable resolution.
- **Validates relative path overrides** (e.g. `=../` or `=./`) on the active filesystem, pruning bogus paths.
- **Topologically sorts** modules by dependency order to compile them in the exact order required.
- **Surgically updates** `build.env` directly if the `--update-env` flag is specified.

### 3. Build
Use the unified build script to compile and package:

```bash
# Build everything (Kernel, Modules, DTBs, and Images)
./build.sh all

# Build only specific components
./build.sh kernel   # Kernel + DTBs + Modules
./build.sh oot      # Only Out-of-Tree modules
./build.sh assemble # Only package images from existing build artifacts
```

## Repository Structure

- `build.sh`: The main entry point for the build process.
- `build.env`: Central configuration file for device-specific variables.
- `build_utils.sh`: Internal helper functions for image assembly and module handling.
- `envsetup.sh`: Bootstrap script for repository initialization.
- `gen_dlkm_sources.py`: Universal OOT module configuration generator and platform whitelister.
- `tools/`: Prebuilt AOSP binaries (mkbootimg, avbtool, etc.).
- `DOCS.md`: Comprehensive technical documentation.

## Build Pipeline Flow

KOMI executes compilation and packaging in five unified phases:

```mermaid
graph TD
    A["Phase 0: Configuration (Defconfig)"] --> B["Phase 1: In-Tree Compilation (Kernel, DTBs, Modules)"]
    B --> C["Phase 2: OOT Module Compilation (Iterative Kbuild)"]
    C --> D["Phase 3: Module Staging (Unified Tree Staging, Strip, Depmod)"]
    D --> E["Phase 4: Image Assembly & Packaging"]
    E --> F{"FLASH_METHOD"}
    F -- "anykernel3" --> G["Build Patch-Flashable Zip (AnyKernel3)"]
    F -- "bootimg" --> H["Build Partition Images (boot, vendor_boot, init_boot, dtbo, *_dlkm)"]
    H --> I["AVB Sign Partition Images"]
```

## Key Features

- **Toolchain Flexibility**: Seamlessly switch between LLVM/Clang and GCC.
- **Automated OOT Building**: Handles complex techpack structures and symbol propagation.
- **Partition Image Assembly**: Automatically generates `boot.img`, `vendor_boot.img`, `vendor_dlkm.img`, and `system_dlkm.img`.
  - *Note*: Traditional `bootimg` flashing method is implemented and working, but still **untested**. Use `anykernel3` for the most reliable deployment.
- **Modular Design**: Easy to extend for new SoC architectures or partition layouts.

For detailed technical information, refer to [DOCS.md](./DOCS.md).
