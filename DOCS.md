# Technical Documentation: Kernel Out-of-tree Module Integration (KOMI)

This document provides a detailed reference for the variables and functions used in KOMI.

## `build.env` Configuration Reference

`build.env` is the central source of truth for device-specific configuration.

### Identity & Architecture

| Variable | Description |
|---|---|
| `DEVICE_NAME` | The name of the target device (used for logging/display). |
| `ARCH` | Target architecture (default: `arm64`). |
| `DEFCONFIG` | Target configuration file. Supports fragmented configs (e.g., `"gki_defconfig vendor/sun_perf.config"`). Note that `savedefconfig` is only supported for single-file configurations. |

### Compiler & Kbuild Configuration

| Variable | Description |
|---|---|
| `KCFLAGS` | Kernel C flags passed to all `make` calls. |
| `HOSTCFLAGS` | Host C flags used for compiled host tools. |
| `LLVM` | Set to `1` to use LLVM/Clang toolchain. Set to `0` for GCC. |
| `LLVM_IAS` | Set to `1` to use the Integrated Assembler. |
| `CROSS_COMPILE` | GCC prefix for the main kernel architecture (e.g., `aarch64-linux-android-`). |
| `CROSS_COMPILE_COMPAT` | GCC prefix for 32-bit compatibility mode. |
| `EXTRA_KBUILD_FLAGS` | Additional Kbuild flags (e.g., `CONFIG_ARCH_SUN=y KERNEL_BUILD=0`). |

### Paths

| Variable | Description |
|---|---|
| `OUT_DIR` | Directory for build artifacts and intermediate objects. |
| `DIST_DIR` | Final directory where packaged images (`.img`) are moved. |
| `AOSP_TOOLS_DIR` | Path to the folder containing AOSP binaries (`mkbootimg`, etc.). |

### Boot Parameters

| Variable | Description |
|---|---|
| `KERNEL_CMDLINE` | Main kernel command line for `boot.img`. |
| `KERNEL_VENDOR_CMDLINE` | Vendor command line for `vendor_boot.img`. |
| `BOARD_BOOTCONFIG` | Bash array of bootconfig parameters for `vendor_boot.img` (Header v4+). |
| `VENDOR_BOOTCONFIG_FILE` / `VENDOR_BOOTCONFIG` | Optional direct parameters to pass custom bootconfig files or space-separated command-line bootconfig parameters directly from the environment. |

### Deployment Configuration

| Variable | Description |
|---|---|
| `FLASH_METHOD` | The output format for the kernel deployment. <br>• `bootimg`: Traditional Android `.img` files (requires `mkbootimg`).<br>• `anykernel3`: A flashable `.zip` archive that patches the kernel into existing images on the device (preserves original ramdisk). |
| `AK3_DIR` | Path to the AnyKernel3 template directory. |
| `AK3_ZIP_NAME` | The name of the resulting flashable zip file. |

### Image & Partition Parameters

| Variable | Description |
|---|---|
| `BOOT_HEADER_VERSION` | Android boot image header version (e.g., `4`). Default fallback is `3`. |
| `BUILD_INIT_BOOT_IMG` | Set to `1` to separate the first-stage generic ramdisk into a standalone `init_boot.img` (Android 13+). |
| `GKI_RAMDISK_PREBUILT_BINARY` | Path to the generic prebuilt ramdisk (GKI ramdisk) containing the first-stage init binary. |
| `KERNEL_IMAGE_NAME` | The name of the kernel binary to package (default: `Image`). |
| `PARTITION_SIZE` | Default size (in bytes) for generated partition images. |

### DTB & DTBO Configuration

| Variable | Description |
|---|---|
| `DTS_OUT_DIR` | Relative path under `$OUT_DIR` where compiled DTBs are located. |
| `MKDTBOIMG_OPTIONS` | Arguments passed to the `mkdtboimg` tool. |
| `DTBO_LIST` | Bash array of DTBO overlay filenames to include in `dtbo.img`. |
| `DTB_LIST` | Bash array of DTB filenames to be concatenated into `vendor_boot.img`. |

### AVB Signing Parameters

| Variable | Description |
|---|---|
| `AVB_SIGN_BOOT_IMG` | Set to `1`, `true`, or `yes` to enable AVB signing on compiled partitions. |
| `AVB_BOOT_PARTITION_SIZE` | Partition size of `boot.img`. |
| `AVB_BOOT_KEY` | Path to the private key used for signing partitions. |
| `AVB_BOOT_ALGORITHM` | AVB signing algorithm (e.g., `SHA256_RSA4096`). |
| `AVB_VENDOR_BOOT_PARTITION_SIZE` | Custom override size for signing `vendor_boot.img` (falls back to `AVB_BOOT_PARTITION_SIZE`). |
| `AVB_INIT_BOOT_PARTITION_SIZE` | Custom override size for signing `init_boot.img` (falls back to `AVB_BOOT_PARTITION_SIZE`). |

### Module Staging & DLKM

| Variable | Description |
|---|---|
| `SYSTEM_DLKM_FS_TYPE` | Filesystem for `system_dlkm` image (`ext4` or `erofs`). |
| `VENDOR_DLKM_FS_TYPE` | Filesystem for `vendor_dlkm` image (`ext4` or `erofs`). |
| `SYSTEM_DLKM_GEN_FLATTEN_IMAGE` | Set to `1` for a flat module directory structure. |
| `SYSTEM_DLKM_MODULES_LIST` | Path to the load list for the system partition. |
| `VENDOR_DLKM_MODULES_LIST` | Path to the load list for the vendor partition. |
| `VENDOR_BOOT_MODULES_LIST` | Path to modules included in the ramdisk. |
| `INITRAMFS_VENDOR_RAMDISK_FRAGMENT_NAME` | Name of the custom vendor boot ramdisk fragment containing compiled modules (e.g. `"dlkm"`). If set, `initramfs.img` is compiled as a standalone fragment. |
| `INITRAMFS_VENDOR_RAMDISK_FRAGMENT_MKBOOTIMG_ARGS` | Optional extra mkbootimg arguments for the fragment. |

### Out-of-Tree (OOT) Modules

| Variable | Description |
|---|---|
| `OOT_MODULE_DIRS` | Directories to search for compiled `.ko` files after OOT building. |
| `DLKM_SOURCES` | Structured list of OOT modules.<br>• *Format*: `"source_path:ROOT_VARIABLE:extra_kbuild_opts"`<br>• `source_path`: Relative path to module source.<br>• `ROOT_VARIABLE`: The variable name the module's Makefile expects for its root path.<br>• `extra_kbuild_opts`: Space-separated list of build flags parsed by the scanner script. |

---

## `build.sh` Function Reference

`build.sh` implements the build logic and phases.

### Build Pipeline Flow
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

### Toolchain Logic
The script enforces mutual exclusivity between LLVM and GCC. If `LLVM=1` is detected, it clears `CROSS_COMPILE` to ensure the kernel's top-level Makefile correctly triggers Clang mode.

### Compilation Functions
- `build_kernel_image()`: Compiles the main kernel binary (`Image`).
- `build_dtbs()`: Compiles device tree blobs.
- `build_modules()`: Compiles in-tree kernel modules.
- `build_oot_modules()`: Iterates through `DLKM_SOURCES`. It automatically extracts `KBUILD_OPTIONS` from local Makefiles and handles symbol propagation via `Module.symvers`.

### Staging & Assembly
- `stage_modules()`: Installs all compiled modules (in-tree and OOT) into a unified staging directory. Handles symbol stripping and `depmod`.
- `assemble_images()`: The final packaging phase.
  1. Generates `dtbo.img` from the compiled overlays.
  2. Generates `vendor_dlkm` and `system_dlkm` partition images using AOSP tools.
  3. Concatenates DTBs into a single unified `dtb.img`.
  4. If `FLASH_METHOD="anykernel3"` is defined, compiles the flashable AnyKernel3 deployment zip and returns early, bypassing all full-partition image packaging.
  5. Otherwise, delegates `boot.img` and `vendor_boot.img` packaging to AOSP's standard `build_boot_images` function with automated module deduplication.
  6. Packages `init_boot.img` under header v4 if `BUILD_INIT_BOOT_IMG=1`.
  7. Runs AVB signing on the resulting partitions.

---

## `envsetup.sh` Workflow

This script is the entry point for new environments:
1. **Cloning**: Clones the build repository to `./build-kernel`.
2. **Symlinking**: Maps the core scripts to the project root for easy access.
3. **Pre-flight Validation**: Checks that the local system has the necessary binaries in `./build-kernel/tools` to successfully package Android images.

---

## `gen_dlkm_sources.py` OOT Source Scanner

The `gen_dlkm_sources.py` script is a universal developer utility that automatically scans and generates correct out-of-tree module configurations for the `DLKM_SOURCES` array in `build.env`.

```mermaid
graph TD
    A["Start gen_dlkm_sources.py"] --> B["1. Match load list (modules.load)"]
    B --> C["2. Dynamic Platform & SoC Deduction"]
    C --> C1{"Target platforms in CLI?"}
    C1 -- "Yes" --> C2["Use CLI arguments as target platforms"]
    C1 -- "No" --> C3["Parse build.env variables (DEVICE_NAME, DEFCONFIG, EXTRA_KBUILD_FLAGS)"]
    C3 --> C4["Extract platform/architecture values recursively from Bazel config .bzl files"]
    C2 --> D["3. Recursive include & Kbuild directory scan"]
    C4 --> D
    D --> D1["Inline recursive include directives parsing"]
    D1 --> D2["Advanced GNU Make function evaluation (wildcard, filter, patsubst, etc.)"]
    D2 --> D3["Verify dynamic relative path overrides on active filesystem"]
    D3 --> E["4. DFS Topological Dependency Sort"]
    E --> F["5. Generate DLKM_SOURCES Array Block"]
    F --> F1{"--update-env passed?"}
    F1 -- "Yes" --> F2["Surgically rewrite build.env directly"]
    F1 -- "No" --> F3["Print topologically sorted block to stdout"]
```

### Execution Flow & Logic
1. **Modules Loader List Matching**: Reads your requested module load list (e.g., `modules.load`) to match exact target drivers and folder names under the OOT modules directory.
2. **Dynamic Platform & SoC Deduction (Zero Hardcoding)**:
   - Auto-detects target platform filters dynamically from active environment variables or by parsing `build.env` (checking `TARGET_PLATFORMS`, `DEVICE_NAME`, `DEFCONFIG`, and `EXTRA_KBUILD_FLAGS`).
   - If a device configuration is loaded (e.g. `DEVICE_NAME="annibale"`), the script automatically searches for the device Bazel configuration `.bzl` file (e.g., `annibale.bzl`), parses its declared `target_name` and recursively traverses its loaded dependencies to extract `target_arch` directly from the architecture config (e.g. `sun` from `sun.bzl`).
   - Dynamically parses `DEFCONFIG` configuration filenames (e.g., `vendor/sun_perf.config` -> `sun`) to extract platform candidates, keeping the script fully generic and portable.
   - Command-line platform arguments override environment-detected targets.
3. **Advanced Makefile & Kbuild Extraction**:
   - **Recursive `include` Directive Parser**: Parses and inline processes standard `include` and `-include` directives recursively, merging variables tables correctly.
   - **Advanced Makefile Functions**: Evaluates common GNU Make functions (`$(wildcard ...)`, `$(filter ...)`, `$(filter-out ...)`, `$(patsubst ...)`, `$(addprefix ...)`, `$(addsuffix ...)`, `$(subst ...)`) recursively during variable substitution.
   - **Operator Assignment Extraction**: Parses all variable operators (`?=`, `:=`, `+=`, `=`) cleanly without operator leakage.
   - **Active Filesystem Override Validation**: Tests dynamic relative path overrides (e.g., `=../` or `=./`) against the actual directory structure on the filesystem. Bogus, non-existent, or absolute system paths are automatically pruned.
4. **Topological Dependency Sort**: Performs a depth-first search (DFS) topological sort to correctly order OOT module paths based on their symbol dependencies, ensuring dependent modules are compiled in the exact order required.
5. **Clean Array Block Generation & Environment Updating**:
   - Formats a topologically sorted, fully configured `DLKM_SOURCES` array block.
   - If `--update-env` is passed, it surgically rewrites the `DLKM_SOURCES` block inside `build.env` directly, fully automating the developer workflow. Otherwise, it prints the block to `stdout`.

---

## Flashing & Deployment Guides

KOMI supports packaging in both partition images (`bootimg`) and seamless flashable zip archives (`anykernel3`). 

Below are comprehensive instructions for flashing, using the **Pixel 6 series (GS101, Android 12+, Boot Header v4)** as a reference design.

### 1. Flashing Method: `bootimg` (Traditional Partition Replacement)

This method flashes partition-level replacements directly using `fastboot`. It requires you to boot the device into the bootloader and flash the individual blocks.

#### Step 1: Boot into Bootloader
```bash
adb reboot bootloader
```

#### Step 2: Flash the Primary Boot and DTBO Partitions
```bash
# Flash the main boot image (contains kernel only when init_boot is present)
fastboot flash boot        dist/boot.img

# Flash the compiled DTBO overlay
fastboot flash dtbo        dist/dtbo.img

# Flash the generic first-stage ramdisk (required for Android 13+ devices)
fastboot flash init_boot   dist/init_boot.img
```

#### Step 3: Flash the Vendor Boot partition (using named fragments if configured)
If `INITRAMFS_VENDOR_RAMDISK_FRAGMENT_NAME="dlkm"` is set, you can flash *only* the compiled modules ramdisk fragment and the DTB to avoid overwriting your stock OEM vendor_boot:
```bash
fastboot flash --dtb dist/dtb.img vendor_boot:dlkm dist/initramfs.img
```
*Otherwise, if using a monolithic vendor boot partition without named fragments, flash the entire image:*
```bash
fastboot flash vendor_boot dist/vendor_boot.img
```

#### Step 4: Flash the Dynamic Module Partitions (in Fastbootd mode)
```bash
# Boot the device into fastbootd
fastboot reboot fastboot

# Flash the system/vendor dynamic loader kernel modules partitions
fastboot flash vendor_dlkm dist/vendor_dlkm.img
fastboot flash system_dlkm dist/system_dlkm.img
```

#### Step 5: Reboot
```bash
fastboot reboot
```

---

### 2. Flashing Method: `anykernel3` (On-Device Flashable ZIP)

This is the recommended deployment method for rapid iteration. AnyKernel3 targets the active `boot` partition on-device and patches only the kernel binary, preserving your stock ramdisk, sepolicy, and configurations.

There are two primary ways to deploy an AnyKernel3 package:

#### Method A: Flashing via Kernel Flasher / Kernel Manager (Recommended for Rooted Users)
The most convenient way to flash the AnyKernel3 zip is directly on-device using a **Kernel Flasher** or **Kernel Manager** app with root permissions.
> [!NOTE]
> Since the user interface and specific buttons depend entirely on the app you choose, exact step-by-step instructions are not provided.

#### Method B: Flashing via Recovery Sideload
If you are not rooted or prefer flashing via recovery, you can use **LineageOS Recovery** (or similar AOSP-derived recoveries that allows flashing unsigned images).

##### Step 1: Boot directly into Sideload mode
LineageOS Recovery supports booting directly into ADB Sideload mode from user space:
```bash
adb reboot sideload
```

##### Step 2: Sideload the generated KOMI AnyKernel3 package
```bash
adb sideload dist/KOMI-Kernel-annibale.zip
```
