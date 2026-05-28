# Agent's Handbook & Repository Context (AGENTS.md)

Welcome, AI Agent! This guide outlines the architecture, pipeline, and guidelines for working on the **Kernel Out-of-tree Module Integration (KOMI)** repository.

---

## 1. Repository Purpose & Architecture

KOMI is a modular, extensible build system for building Android kernels and packaging Android-compatible partition images without the strict enforcement of GKI (Generic Kernel Image) and KMI (Kernel Module Interface). It separates **compilation mechanics** (`build.sh`, `build_utils.sh`) from **device-specific configuration** (`build.env`).

### Key Partitions Generated:
- **`boot.img`**: Standard Android boot image (kernel binary, optional generic first-stage ramdisk).
- **`vendor_boot.img`**: Staged DTBs, vendor ramdisk, bootconfig, and kernel command line.
- **`init_boot.img`**: Android 13+ partition containing only the generic first-stage ramdisk when `boot.img` is configured as kernel-only.
- **`dtbo.img`**: Concatenated DTBO overlays.
- **`vendor_dlkm.img`** & **`system_dlkm.img`**: Stage-packaged dynamically loaded kernel modules with verified filesystem layouts.

---

## 2. Key Components & Execution Flow

### Core Scripts:
1. **[build.sh](file:///media/harumajati/NVME/Workspace/komi/build.sh)**: Core make wrapper. Controls the phases:
   - **Phase 0**: Configuration (`defconfig`, `savedefconfig`).
   - **Phase 1**: Compilation of Kernel, DTBs, and In-Tree Modules.
   - **Phase 2**: Iterative compilation of Out-Of-Tree (OOT) modules defined in `DLKM_SOURCES`.
   - **Phase 3**: Unification and staging of all modules under a unified tree.
   - **Phase 4**: Packaging and assembly of the images and/or AnyKernel3 deployment packages.
2. **[build_utils.sh](file:///media/harumajati/NVME/Workspace/komi/build_utils.sh)**: Synced AOSP-derived utility library containing the functions `build_boot_images`, `build_vendor_dlkm`, `build_system_dlkm`, etc.
3. **[envsetup.sh](file:///media/harumajati/NVME/Workspace/komi/envsetup.sh)**: Bootstraps the workspace. Clones this repository into the kernel root, cleans up root directory clutter, and symlinks **only** `build.sh` and `build.env` to the kernel root workspace.

---

## 3. Important Implementation Standards

When modifying the build scripts or working within this repository, always adhere to the following standards:

### A. Environment Sourcing Discipline
- Always source `build.env` inside `set -a` and `set +a` blocks so that all configurations are automatically exported to subshells and functions.
- Never source `build_utils.sh` from the current working directory (`$CWD`). Instead, determine the absolute repository path dynamically using `readlink -f` on the script source (`${BASH_SOURCE[0]}`) and source it from the repository folder.

### B. Boot Image Assembly Delegation
- Do not use custom `mkbootimg` parsing strings inside `build.sh`. Instead, set up the AOSP standard environment variables and delegate packaging to `build_boot_images` in `build_utils.sh`.
- Required variables:
  - `MKBOOTIMG_PATH`: Absolute path to `mkbootimg`.
  - `BOOT_IMAGE_HEADER_VERSION`: Maps to `BOOT_HEADER_VERSION`.
  - `KERNEL_BINARY_PATH`: Maps to compiled kernel image path.
  - `DTB_IMAGE`: Path to compiled, concatenated `dtb.img`.
  - `BUILD_BOOT_IMG=1`.

### C. Bootconfig & Deprecation Warning
- To avoid deprecation warnings from AOSP's `build_boot_images`, do not export space-separated strings as `VENDOR_BOOTCONFIG`.
- Instead, convert the `BOARD_BOOTCONFIG` array parameters into a temporary file (`$OUT_DIR/vendor-bootconfig.img`) and export `VENDOR_BOOTCONFIG_FILE` to pass it directly.

### D. DLKM Module Deduplication
- Modules loaded in `vendor_boot` must not be loaded again in `vendor_dlkm.img` to avoid wasted memory and runtime errors.
- Ensure that after staging ramdisk modules, `build_vendor_boot_modules()` copies the generated `modules.load` file to `$DIST_DIR/modules.load`. The `build_vendor_dlkm()` function in `build_utils.sh` will automatically detect and deduct these modules from `vendor_dlkm.img`.

### E. `init_boot.img` Handler
- If `BUILD_INIT_BOOT_IMG=1` is set:
  - Temporarily unset `GKI_RAMDISK_PREBUILT_BINARY` before calling `build_boot_images()` so that `boot.img` is compiled as kernel-only with no ramdisk.
  - Package `init_boot.img` separately using `mkbootimg --header_version 4 --ramdisk <prebuilt_ramdisk_path>`.
  - If `AVB_SIGN_BOOT_IMG` is enabled, sign it under the `init_boot` partition using `avbtool`.

### F. AVB Signing
- Always guard custom AVB `sign_image()` calls with robust string comparisons (`"$AVB_SIGN_BOOT_IMG" = "1" || ...`) to prevent unary operator errors.
- Sign `vendor_boot` and `init_boot` partitions manually after `build_boot_images` runs using `avbtool` and standard environment settings.

---

## 4. Troubleshooting & Developer Guidelines

- **Missing tools**: Binaries like `mkbootimg`, `avbtool`, `mkdtboimg` are located under `tools/bin`. Ensure `PATH` incorporates `TOOLS_DIR` before attempting image packaging.
- **Testing**: Avoid executing test builds on this repository directly unless you are specifically compiling in a kernel-equipped environment. Use syntax checks (`bash -n`) to validate shell script logic.
- **Git Commit Etiquette**: Follow the Linux kernel commit guidelines:
  - **Subject line (Title)**: Limit to 50 characters. Start with a lowercase area/subsystem prefix followed by a colon and a space (e.g., `build: ...`, `env: ...`, `boot: ...`). The first word after the prefix should be capitalized, written in the imperative mood (e.g., "Add support", not "Added support" or "Adds support"), with no ending punctuation.
  - **Commit Body**: Wrap lines at 72 characters. Separate the body from the subject with a single blank line. Explain *why* the change is necessary, describing the problem and the solution clearly. Focus on the *why* and *what* rather than repeating the code changes.
  - **Developer Tags**: Include standard tags (e.g., `Signed-off-by: Name <email>`, `Reported-by:`, `Assisted-by: AI Name AI-version`) at the end of the commit body where appropriate.
