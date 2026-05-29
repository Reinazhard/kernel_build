#!/usr/bin/env python3
import os
import re
import sys

def parse_bzl_targets(filepath):
    targets = []
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
            # Find name = "target_name" in rules/macros
            matches = re.findall(r'name\s*=\s*"([^"]+)"', content)
            for m in matches:
                if m not in targets:
                    targets.append(m)
    except Exception:
        pass
    return targets

def parse_makefile_targets(filepath):
    targets = []
    root_var = None
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            for line in f:
                line_lower = line.lower()
                # Skip ccflags/cflags/cppflags lines to avoid matching preprocessor variables
                if any(x in line_lower for x in ('ccflags', 'cflags', 'cppflags')):
                    continue
                line = line.strip()
                # Find obj-m += name.o, obj-y += name.o, or obj-$(CONFIG_...) += name.o
                m_obj = re.search(r'\bobj-[a-zA-Z0-9_$()_-]+\s*\+?=\s*([a-zA-Z0-9_-]+)\.o', line)
                if m_obj:
                    targets.append(m_obj.group(1))
                
                # Find ROOT, PATH, or DIR variables: VARIABLE_ROOT ?= ... or VARIABLE_ROOT = ...
                # Supports assignments anywhere on the line, e.g. within KBUILD_OPTIONS
                # Avoids matching C preprocessor definitions like -DVAR_ROOT=
                m_root = re.search(r'(?<!-D)(?<!-)\b([A-Z0-9_-]+_(?:ROOT|PATH|DIR))\s*(?:\?|:=|\+=|=)', line)
                if m_root:
                    candidate = m_root.group(1)
                    if (candidate != "KERNEL_ROOT" and 
                        "_INC_" not in candidate and 
                        "DATARMNET" not in candidate and 
                        "RMNET_CORE" not in candidate):
                        root_var = candidate
    except Exception:
        pass
    return targets, root_var

def parse_makefile_dependencies(filepath):
    deps = []
    variables = {}
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.read().splitlines()
            
            # 1. Parse variable assignments
            for line in lines:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                # Match: VAR = value or VAR := value or VAR += value
                m_var = re.match(r'^\s*([A-Za-z0-9_-]+)\s*(?:\?|:=|\+=|=)\s*(.*)', line)
                if m_var:
                    name = m_var.group(1).strip()
                    val = m_var.group(2).strip()
                    variables[name] = val
                    
            # 2. Parse dependencies with variable substitution
            for line in lines:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                
                # Perform variable substitution: $(VAR) -> value
                substituted_line = line
                for var_ref in re.findall(r'\$\(([A-Za-z0-9_-]+)\)', substituted_line):
                    if var_ref in variables:
                        substituted_line = substituted_line.replace(f"$({var_ref})", variables[var_ref])
                        
                # Find KBUILD_EXTRA_SYMBOLS=.../<dep_folder>/Module.symvers anywhere in the line
                matches = re.findall(r'\bKBUILD_EXTRA_SYMBOLS\s*(?:\+?=|:=)\s*.*?(?:\.\./|/)([^/]+)/Module\.symvers', substituted_line)
                for m in matches:
                    if m not in deps:
                        deps.append(m)
    except Exception:
        pass
    return deps

def scan_directory_configs(dir_path, platforms=None):
    configs = {}
    if not os.path.isdir(dir_path):
        return configs
        
    for root, dirs, files in os.walk(dir_path):
        for f in files:
            name_lower = f.lower()
            is_generic = f in ('Makefile', 'Kbuild', 'dependency.mk', 'EnableBazel.mk')
            if f == 'Android.mk':
                continue
            # If the file is platform-specific (.conf or non-generic .mk), only keep if it matches target SoC platforms if specified
            if not is_generic and (f.endswith('.conf') or f.endswith('.mk')):
                if platforms and not any(p in name_lower for p in platforms):
                    continue
                
            if f in ('Makefile', 'Kbuild') or f.endswith('.mk') or f.endswith('.conf'):
                filepath = os.path.join(root, f)
                try:
                    with open(filepath, 'r', encoding='utf-8', errors='ignore') as file:
                        content = file.read()
                        # Join backslash continuation lines
                        content = content.replace('\\\n', ' ').replace('\\\r\n', ' ')
                        for line in content.splitlines():
                            line = line.strip()
                            if not line or line.startswith('#'):
                                continue
                            
                            # 1. Parse KBUILD_OPTIONS assignments
                            m_kbuild = re.search(r'\bKBUILD_OPTIONS\s*(?:\?|:=|\+=|=)\s*(.*)', line)
                            if m_kbuild:
                                opt_str = m_kbuild.group(1).strip()
                                for key, val in re.findall(r'\b([a-zA-Z0-9_-]+)=(\S+)', opt_str):
                                    if '$(' in val or ')' in val:
                                        continue
                                    if key == 'KBUILD_EXTRA_SYMBOLS':
                                        continue
                                    if key.endswith('_ROOT') or key.endswith('_PATH') or key.endswith('_DIR'):
                                        continue
                                    # If the option is a target architecture option, ignore it if it doesn't match active platforms
                                    m_arch = re.match(r'^CONFIG_(?:ARCH|SOC)_([A-Za-z0-9_-]+)', key)
                                    if m_arch:
                                        arch_suffix = m_arch.group(1).lower()
                                        if platforms and not any(p in arch_suffix or arch_suffix in p for p in platforms):
                                            continue
                                    if (val.startswith('\\"') and val.endswith('\\"')) or (val.startswith('\\\'') and val.endswith('\\\'')):
                                        pass
                                    else:
                                        val = val.strip('"\'')
                                    configs[key] = val
                                continue
                            
                            # 2. Parse direct CONFIG_* or MODNAME assignments
                            m_direct = re.search(r'^\s*(?:export\s+)?\b(CONFIG_[A-Z0-9_-]+|MODNAME)\s*(?:\?|:=|\+=|=)\s*(\S+)', line)
                            if m_direct:
                                key = m_direct.group(1)
                                val = m_direct.group(2)
                                if '$(' in val or ')' in val:
                                    continue
                                if key == 'KBUILD_EXTRA_SYMBOLS':
                                    continue
                                if key.endswith('_ROOT') or key.endswith('_PATH') or key.endswith('_DIR'):
                                    continue
                                # If the option is a target architecture option, ignore it if it doesn't match active platforms
                                m_arch = re.match(r'^CONFIG_(?:ARCH|SOC)_([A-Za-z0-9_-]+)', key)
                                if m_arch:
                                    arch_suffix = m_arch.group(1).lower()
                                    if platforms and not any(p in arch_suffix or arch_suffix in p for p in platforms):
                                        continue
                                if (val.startswith('\\"') and val.endswith('\\"')) or (val.startswith('\\\'') and val.endswith('\\\'')):
                                    pass
                                else:
                                    val = val.strip('"\'')
                                configs[key] = val
                except Exception:
                    pass
    return configs


def get_rollup_path(rel_path, oot_dir):
    parts = rel_path.split('/')
    
    # Traverse from the shallowest directory under oot_dir down to the full path.
    # The first ancestor containing a Makefile or Kbuild is our rolled-up path.
    for i in range(1, len(parts) + 1):
        ancestor = '/'.join(parts[:i])
        ancestor_full = os.path.join(os.path.dirname(oot_dir.rstrip('/')), ancestor)
        
        # Ensure we are inside the out-of-tree directory
        if ancestor.startswith(os.path.basename(oot_dir.rstrip('/')) + '/'):
            if os.path.isdir(ancestor_full):
                if any(os.path.isfile(os.path.join(ancestor_full, f)) for f in ('Makefile', 'Kbuild')):
                    return ancestor
                    
    return rel_path

def topological_sort(nodes, edges):
    visited = {}
    result = []
    
    def dfs(node):
        if visited.get(node) == 'visiting':
            return
        if visited.get(node) == 'visited':
            return
            
        visited[node] = 'visiting'
        for dep in edges.get(node, []):
            if dep in nodes:
                dfs(dep)
        visited[node] = 'visited'
        result.append(node)
        
    for node in sorted(nodes):
        if node not in visited:
            dfs(node)
    return result

def parse_build_env():
    env_vars = {}
    # Check current working directory, then script's directory for build.env
    paths = [
        os.path.join(os.getcwd(), 'build.env'),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'build.env')
    ]
    for p in paths:
        if os.path.isfile(p):
            try:
                with open(p, 'r', encoding='utf-8', errors='ignore') as f:
                    for line in f:
                        line = line.strip()
                        if not line or line.startswith('#'):
                            continue
                        m = re.match(r'^\s*(?:export\s+)?([A-Za-z0-9_-]+)\s*=\s*(.*)', line)
                        if m:
                            key = m.group(1)
                            val = m.group(2).strip('"\'')
                            env_vars[key] = val
                break
            except Exception:
                pass
    return env_vars

def main():
    if len(sys.argv) < 3:
        print("Usage: python3 gen_dlkm_sources.py <oot_modules_dir> <modules_list_file> [platform1 platform2 ...]")
        sys.exit(1)
        
    oot_dir = sys.argv[1]
    modules_file = sys.argv[2]
    
    # Detect target platforms:
    # 1. Trailing command-line arguments override everything
    platforms = [p.lower() for p in sys.argv[3:]]
    if not platforms:
        # Load variables from build.env file if present
        env_vars = parse_build_env()
        
        # 2. Check TARGET_PLATFORMS environment variable or parsed build.env variable
        target_env = os.environ.get("TARGET_PLATFORMS") or env_vars.get("TARGET_PLATFORMS", "")
        if target_env:
            platforms.extend([p.strip().lower() for p in re.split(r'[,\s]+', target_env) if p.strip()])
            
        # 3. Check DEVICE_NAME environment variable or parsed build.env variable
        device_env = os.environ.get("DEVICE_NAME") or env_vars.get("DEVICE_NAME", "")
        if device_env:
            platforms.append(device_env.strip().lower())
            
        # 4. Check EXTRA_KBUILD_FLAGS environment variable or parsed build.env variable
        extra_flags = os.environ.get("EXTRA_KBUILD_FLAGS") or env_vars.get("EXTRA_KBUILD_FLAGS", "")
        if extra_flags:
            matches = re.findall(r'\bCONFIG_(?:ARCH|SOC)_([A-Za-z0-9_-]+)\s*=\s*y\b', extra_flags)
            if matches:
                platforms.extend([m.lower() for m in matches])
                
        # De-duplicate while preserving order
        seen = set()
        platforms = [x for x in platforms if not (x in seen or seen.add(x))]
    
    if not os.path.isdir(oot_dir):
        print(f"Error: Directory {oot_dir} not found.")
        sys.exit(1)
        
    if not os.path.isfile(modules_file):
        print(f"Error: File {modules_file} not found.")
        sys.exit(1)
        
    # Read modules load list
    wanted_modules = set()
    with open(modules_file, 'r') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            # Remove path and .ko suffix
            name = os.path.basename(line)
            if name.endswith('.ko'):
                name = name[:-3]
            # Replace dashes with underscores because sometimes rule/module names mismatch
            wanted_modules.add(name.replace('-', '_'))
            
    # Scan the OOT directory
    # We map: target_name -> (source_subdir, root_variable)
    mapping = {}
    # We map: source_subdir -> list of dependency folder suffixes (e.g. 'mmrm-driver')
    path_dependencies = {}
    scanned_path_to_root_var = {}
    
    for root, dirs, files in os.walk(oot_dir):
        targets = []
        root_var = None
        deps = []
        
        # Parse all Makefiles/Kbuilds in this directory
        for f in files:
            if f in ('Makefile', 'Kbuild'):
                makefile_path = os.path.join(root, f)
                t, rv = parse_makefile_targets(makefile_path)
                targets.extend(t)
                if rv and not root_var:
                    root_var = rv
                d = parse_makefile_dependencies(makefile_path)
                for dep in d:
                    if dep not in deps:
                        deps.append(dep)
            
        # Also parse bzl files in the same directory for rule/macro target names
        for f in files:
            if f.endswith('.bzl'):
                bzl_targets = parse_bzl_targets(os.path.join(root, f))
                targets.extend(bzl_targets)
                
        if targets or deps:
            rel_path = os.path.relpath(root, os.path.dirname(oot_dir))
            path_dependencies[rel_path] = deps
        if targets:
            for t in targets:
                t_clean = t.replace('-', '_')
                # If we don't have a root_var, try to search up the directory tree or use directory name
                cur_root_var = root_var
                if not cur_root_var:
                    # Look in parent Makefile
                    parent_makefile = os.path.join(os.path.dirname(root), 'Makefile')
                    if os.path.isfile(parent_makefile):
                        _, p_root = parse_makefile_targets(parent_makefile)
                        cur_root_var = p_root
                        
                if not cur_root_var:
                    # Guess based on folder name: e.g. video-driver -> VIDEO_ROOT
                    folder_name = os.path.basename(root)
                    if folder_name.endswith('-driver') or folder_name.endswith('-kernel') or folder_name.endswith('-modules'):
                        clean_folder = folder_name.replace('-driver', '').replace('-kernel', '').replace('-modules', '').upper()
                        cur_root_var = f"{clean_folder}_ROOT"
                    else:
                        cur_root_var = ""
                        
                mapping[t_clean] = (rel_path, cur_root_var)
            scanned_path_to_root_var[rel_path] = cur_root_var
                
    # Identify wanted resolved paths
    found_paths = set()
    path_to_root_var = {}
    not_found_modules = set()
    
    for mod in wanted_modules:
        path = None
        root_var = None
        if mod in mapping:
            path, root_var = mapping[mod]
        else:
            # Try partial matching or fallback
            for target_name, (p, rv) in mapping.items():
                if mod in target_name or target_name in mod:
                    path, root_var = p, rv
                    break
        
        if path:
            rolled_path = get_rollup_path(path, oot_dir)
            if rolled_path != path:
                path = rolled_path
                root_var = scanned_path_to_root_var.get(rolled_path, root_var)
                
            found_paths.add(path)
            path_to_root_var[path] = root_var
        else:
            not_found_modules.add(mod)
            
    # Resolve topological dependency edges between found paths
    edges = {}
    for path in found_paths:
        edges[path] = []
        # Accumulate dependencies for this path and any subfolders rolled into it
        accumulated_deps = []
        for sub_path, sub_deps in path_dependencies.items():
            if sub_path == path or get_rollup_path(sub_path, oot_dir) == path:
                for dep in sub_deps:
                    if dep not in accumulated_deps:
                        accumulated_deps.append(dep)
                        
        for dep in accumulated_deps:
            # Search for another path in found_paths where dep appears as a path component
            for other_path in found_paths:
                if other_path != path and dep in other_path.split('/'):
                    edges[path].append(other_path)
                    
    # Sort paths topologically based on build dependencies
    sorted_found_paths = topological_sort(found_paths, edges)
    
    # Generate DLKM_SOURCES
    print("\n# --- Automatically Generated DLKM_SOURCES ---")
    print("DLKM_SOURCES=(")
    for path in sorted_found_paths:
        root_var = path_to_root_var[path]
        configs = scan_directory_configs(os.path.join(os.path.dirname(oot_dir), path), platforms)
        
        # Dynamically assign MODNAME if missing in configs
        if 'MODNAME' not in configs:
            # Completely filter out template/macro strings containing format braces
            matched_targets = [
                t for t, (p, rv) in mapping.items() 
                if get_rollup_path(p, oot_dir) == path and '{' not in t and '}' not in t
            ]
            
            # Prioritize wanted modules first
            wanted_matched = [t for t in matched_targets if t in wanted_modules]
            if wanted_matched:
                configs['MODNAME'] = sorted(wanted_matched)[0]
            elif matched_targets:
                configs['MODNAME'] = sorted(matched_targets)[0]
                
        config_opts = " ".join(f"{k}={v}" for k, v in sorted(configs.items()))
        if config_opts:
            print(f'    "{path}:{root_var}:{config_opts}"')
        else:
            print(f'    "{path}:{root_var}"')
    print(")")
    
    # Print not found modules at the bottom
    if not_found_modules:
        print("\n# --- Modules Not Found in OOT Source Scan (In-Tree / GKI) ---")
        for mod in sorted(not_found_modules):
            print(f'# "{mod}.ko" not found in OOT source scan')

if __name__ == '__main__':
    main()
