# Technical Documentation: Kernel Out-of-tree Module Integration (KOMI)

This document provides a detailed reference for the variables and functions used in KOMI.

## `build.env` Configuration Reference

`build.env` is the central source of truth for device-specific configuration.

### Identity & Architecture
- `DEVICE_NAME`: The name of the target device (used for logging/display).
- `ARCH`: Target architecture (default: `arm64`).
- `DEFCONFIG`: Target configuration file. Supports fragmented configs (e.g., `"gki_defconfig vendor/sun_perf.config"`). Note that `save_defconfig` is only supported for single-file configurations.

### Compiler & Kbuild Configuration
- `KCFLAGS`: Kernel C flags passed to all `make` calls.
- `HOSTCFLAGS`: Host C flags used for compiled host tools.
- `LLVM`: Set to `1` to use LLVM/Clang toolchain. Set to `0` for GCC.
- `LLVM_IAS`: Set to `1` to use the Integrated Assembler.
- `CROSS_COMPILE`: GCC prefix for the main kernel architecture (e.g., `aarch64-linux-android-`).
- `CROSS_COMPILE_COMPAT`: GCC prefix for 32-bit compatibility mode.
- `EXTRA_KBUILD_FLAGS`: Additional Kbuild flags (e.g., `CONFIG_ARCH_SUN=y`).

### Paths
- `OUT_DIR`: Directory for build artifacts and intermediate objects.
- `DIST_DIR`: Final directory where packaged images (`.img`) are moved.
- `AOSP_TOOLS_DIR`: Path to the folder containing AOSP binaries (`mkbootimg`, etc.).

### Boot Parameters
- `KERNEL_CMDLINE`: Main kernel command line for `boot.img`.
- `KERNEL_VENDOR_CMDLINE`: Vendor command line for `vendor_boot.img`.
- `BOARD_BOOTCONFIG`: Bash array of bootconfig parameters for `vendor_boot.img` (Header v4+).
- `VENDOR_BOOTCONFIG_FILE` / `VENDOR_BOOTCONFIG`: Optional direct parameters to pass custom bootconfig files or space-separated command-line bootconfig parameters directly from the environment.

### Deployment Configuration
- `FLASH_METHOD`: The output format for the kernel deployment.
  - `bootimg`: Traditional Android `.img` files (requires `mkbootimg`).
  - `anykernel3`: A flashable `.zip` archive that patches the kernel into existing images on the device (preserves original ramdisk).
- `AK3_DIR`: Path to the AnyKernel3 template directory.
- `AK3_ZIP_NAME`: The name of the resulting flashable zip file.

### Image & Partition Parameters
- `BOOT_HEADER_VERSION`: Android boot image header version (e.g., `4`). Default fallback is `3`.
- `BUILD_INIT_BOOT_IMG`: Set to `1` to separate the first-stage generic ramdisk into a standalone `init_boot.img` (Android 13+).
- `GKI_RAMDISK_PREBUILT_BINARY`: Path to the generic prebuilt ramdisk (GKI ramdisk) containing the first-stage init binary.
- `KERNEL_IMAGE_NAME`: The name of the kernel binary to package (default: `Image`).
- `PARTITION_SIZE`: Default size (in bytes) for generated partition images.

### DTB & DTBO Configuration
- `DTS_OUT_DIR`: Relative path under `$OUT_DIR` where compiled DTBs are located.
- `MKDTBOIMG_OPTIONS`: Arguments passed to the `mkdtboimg` tool.
- `DTBO_LIST`: Bash array of DTBO overlay filenames to include in `dtbo.img`.
- `DTB_LIST`: Bash array of DTB filenames to be concatenated into `vendor_boot.img`.

### AVB Signing Parameters
- `AVB_SIGN_BOOT_IMG`: Set to `1`, `true`, or `yes` to enable AVB signing on compiled partitions.
- `AVB_BOOT_PARTITION_SIZE`: Partition size of `boot.img`.
- `AVB_BOOT_KEY`: Path to the private key used for signing partitions.
- `AVB_BOOT_ALGORITHM`: AVB signing algorithm (e.g., `SHA256_RSA4096`).
- `AVB_VENDOR_BOOT_PARTITION_SIZE`: Custom override size for signing `vendor_boot.img` (falls back to `AVB_BOOT_PARTITION_SIZE`).
- `AVB_INIT_BOOT_PARTITION_SIZE`: Custom override size for signing `init_boot.img` (falls back to `AVB_BOOT_PARTITION_SIZE`).

### Module Staging & DLKM
- `SYSTEM_DLKM_FS_TYPE`: Filesystem for `system_dlkm` image (`ext4` or `erofs`).
- `VENDOR_DLKM_FS_TYPE`: Filesystem for `vendor_dlkm` image (`ext4` or `erofs`).
- `SYSTEM_DLKM_GEN_FLATTEN_IMAGE`: Set to `1` for a flat module directory structure.
- `SYSTEM_DLKM_MODULES_LIST`: Path to the load list for the system partition.
- `VENDOR_DLKM_MODULES_LIST`: Path to the load list for the vendor partition.
- `VENDOR_BOOT_MODULES_LIST`: Path to modules included in the ramdisk.

### Out-of-Tree (OOT) Modules
- `OOT_MODULE_DIRS`: Directories to search for compiled `.ko` files after OOT building.
- `DLKM_SOURCES`: Structured list of OOT modules.
  - Format: `"source_path:target_partition:ROOT_VARIABLE"`
  - `source_path`: Relative path to module source.
  - `target_partition`: Partition to install into.
  - `ROOT_VARIABLE`: The variable name the module's Makefile expects for its root path.

---

## `build.sh` Function Reference

`build.sh` implements the build logic and phases.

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
