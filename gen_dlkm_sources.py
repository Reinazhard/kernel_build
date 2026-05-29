#!/usr/bin/env python3
import os
import re
import sys
import glob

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

def match_pattern(word, pattern):
    if '%' in pattern:
        prefix, suffix = pattern.split('%', 1)
        return word.startswith(prefix) and word.endswith(suffix) and len(word) >= len(prefix) + len(suffix)
    return word == pattern

def eval_wildcard(pattern, current_dir):
    if not pattern:
        return ""
    old_cwd = os.getcwd()
    if current_dir and os.path.isdir(current_dir):
        os.chdir(current_dir)
    try:
        words = pattern.split()
        results = []
        for w in words:
            matched = glob.glob(w)
            results.extend(matched)
        return " ".join(results)
    except Exception:
        return ""
    finally:
        os.chdir(old_cwd)

def eval_filter(patterns_str, text_str):
    patterns = patterns_str.split()
    words = text_str.split()
    filtered = []
    for w in words:
        if any(match_pattern(w, p) for p in patterns):
            filtered.append(w)
    return " ".join(filtered)

def eval_filter_out(patterns_str, text_str):
    patterns = patterns_str.split()
    words = text_str.split()
    filtered = []
    for w in words:
        if not any(match_pattern(w, p) for p in patterns):
            filtered.append(w)
    return " ".join(filtered)

def eval_patsubst(pattern, replacement, text):
    words = text.split()
    results = []
    for w in words:
        if '%' in pattern:
            prefix, suffix = pattern.split('%', 1)
            if w.startswith(prefix) and w.endswith(suffix) and len(w) >= len(prefix) + len(suffix):
                middle = w[len(prefix):len(w)-len(suffix)]
                if '%' in replacement:
                    rep_prefix, rep_suffix = replacement.split('%', 1)
                    results.append(rep_prefix + middle + rep_suffix)
                else:
                    results.append(replacement)
            else:
                results.append(w)
        else:
            if w == pattern:
                results.append(replacement)
            else:
                results.append(w)
    return " ".join(results)

def eval_addprefix(prefix, text):
    return " ".join(prefix + w for w in text.split())

def eval_addsuffix(suffix, text):
    return " ".join(w + suffix for w in text.split())

def eval_subst(from_str, to_str, text):
    return text.replace(from_str, to_str)

def evaluate_expression(expr, variables, current_dir=None):
    resolved = expr
    for _ in range(50):
        m = re.search(r'\$\(([^()]+)\)', resolved)
        if not m:
            break
        inner_content = m.group(1)
        parts = inner_content.split(' ', 1)
        func_name = parts[0].strip()
        
        eval_val = ""
        if len(parts) == 2 and func_name in ('wildcard', 'filter', 'filter-out', 'patsubst', 'addprefix', 'addsuffix', 'subst'):
            args_str = parts[1]
            args = args_str.split(',')
            
            if func_name == 'wildcard':
                eval_val = eval_wildcard(args[0].strip(), current_dir)
            elif func_name == 'filter':
                pats = args[0].strip()
                txt = args[1].strip() if len(args) > 1 else ""
                eval_val = eval_filter(pats, txt)
            elif func_name == 'filter-out':
                pats = args[0].strip()
                txt = args[1].strip() if len(args) > 1 else ""
                eval_val = eval_filter_out(pats, txt)
            elif func_name == 'patsubst':
                pat = args[0].strip()
                rep = args[1].strip() if len(args) > 1 else ""
                txt = args[2].strip() if len(args) > 2 else ""
                eval_val = eval_patsubst(pat, rep, txt)
            elif func_name == 'addprefix':
                prefix = args[0].strip()
                txt = args[1].strip() if len(args) > 1 else ""
                eval_val = eval_addprefix(prefix, txt)
            elif func_name == 'addsuffix':
                suffix = args[0].strip()
                txt = args[1].strip() if len(args) > 1 else ""
                eval_val = eval_addsuffix(suffix, txt)
            elif func_name == 'subst':
                frm = args[0]
                to = args[1] if len(args) > 1 else ""
                txt = args[2] if len(args) > 2 else ""
                eval_val = eval_subst(frm, to, txt)
        else:
            var_name = inner_content.strip()
            eval_val = variables.get(var_name, "")
            
        resolved = resolved[:m.start()] + eval_val + resolved[m.end():]
        
    return resolved

def evaluate_condition(cond_str, variables, current_dir=None):
    cond_str = cond_str.strip()
    resolved = evaluate_expression(cond_str, variables, current_dir)

    # Parse arguments
    # Case 1: (arg1, arg2)
    m_paren = re.match(r'^\((.*)\)$', resolved)
    if m_paren:
        parts = m_paren.group(1).split(',', 1)
        if len(parts) == 2:
            return parts[0].strip() == parts[1].strip()
        else:
            return False

    # Case 2: "arg1" "arg2" or 'arg1' 'arg2'
    m_quotes = re.match(r'^["\'](.*?)["\']\s+["\'](.*?)["\']$', resolved)
    if m_quotes:
        return m_quotes.group(1) == m_quotes.group(2)

    return False

def get_active_makefile_lines(filepath, platforms=None, variables=None, visited=None):
    if visited is None:
        visited = set()
    if variables is None:
        variables = {}
        if platforms:
            for p in platforms:
                variables[f"CONFIG_ARCH_{p.upper()}"] = "y"
                variables[f"CONFIG_SOC_{p.upper()}"] = "y"

    filepath = os.path.abspath(filepath)
    if filepath in visited:
        return [], variables
    visited.add(filepath)

    active_lines = []
    current_dir = os.path.dirname(filepath)

    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
            content = content.replace('\\\n', ' ').replace('\\\r\n', ' ')
            lines = content.splitlines()
            
            if_stack = []
            for line in lines:
                stripped = line.strip()
                if not stripped:
                    continue
                
                # Check for conditional lines
                m_ifeq = re.match(r'^\s*ifeq\s+(.*)', stripped)
                if m_ifeq:
                    cond_val = evaluate_condition(m_ifeq.group(1), variables, current_dir)
                    if_stack.append(cond_val)
                    continue
                    
                m_ifneq = re.match(r'^\s*ifneq\s+(.*)', stripped)
                if m_ifneq:
                    cond_val = not evaluate_condition(m_ifneq.group(1), variables, current_dir)
                    if_stack.append(cond_val)
                    continue
                    
                if stripped.startswith('else'):
                    if if_stack:
                        if_stack[-1] = not if_stack[-1]
                    continue
                    
                if stripped.startswith('endif'):
                    if if_stack:
                        if_stack.pop()
                    continue
                    
                is_active = all(if_stack)
                if not is_active:
                    continue
                
                # Check for include directives
                m_inc = re.match(r'^\s*-?include\s+(.*)', stripped)
                if m_inc:
                    include_paths = m_inc.group(1).split()
                    for path_pattern in include_paths:
                        vars_in_path = re.findall(r'\$\(([A-Za-z0-9_-]+)\)', path_pattern)
                        for var_name in vars_in_path:
                            if var_name.endswith('_ROOT') or var_name.endswith('_PATH') or var_name.endswith('_DIR'):
                                if var_name not in variables or not variables[var_name]:
                                    # Try different candidates
                                    for candidate in ["", "./", "../", "..", "../../"]:
                                        test_vars = variables.copy()
                                        test_vars[var_name] = candidate
                                        eval_path = evaluate_expression(path_pattern, test_vars, current_dir)
                                        eval_path = os.path.normpath(eval_path)
                                        
                                        possible_paths = [
                                            os.path.join(current_dir, eval_path),
                                            os.path.join(os.getcwd(), eval_path),
                                            eval_path
                                        ]
                                        if any(os.path.isfile(p) for p in possible_paths):
                                            variables[var_name] = candidate
                                            break
                        
                        resolved_path = evaluate_expression(path_pattern, variables, current_dir)
                        resolved_path = os.path.normpath(resolved_path)
                        
                        actual_file = None
                        possible_paths = [
                            os.path.join(current_dir, resolved_path),
                            os.path.join(os.getcwd(), resolved_path),
                            resolved_path
                        ]
                        for p in possible_paths:
                            if os.path.isfile(p):
                                actual_file = p
                                break
                                
                        if actual_file:
                            inc_lines, variables = get_active_makefile_lines(actual_file, platforms, variables, visited)
                            active_lines.extend(inc_lines)
                    continue

                # Store local variable assignments
                m_var = re.match(r'^\s*([A-Za-z0-9_-]+)\s*(?:\?=|:=|\+=|=)\s*(.*)', stripped)
                if m_var:
                    name = m_var.group(1).strip()
                    val = m_var.group(2).strip()
                    evaluated_val = evaluate_expression(val, variables, current_dir)
                    variables[name] = evaluated_val
                    
                active_lines.append(stripped)
    except Exception:
        pass

    return active_lines, variables

def parse_makefile_targets(filepath, platforms=None):
    targets = []
    root_var = None
    lines, variables = get_active_makefile_lines(filepath, platforms)
    for line in lines:
        line_lower = line.lower()
        if any(x in line_lower for x in ('ccflags', 'cflags', 'cppflags')):
            continue
        m_obj = re.search(r'\bobj-[a-zA-Z0-9_$()_-]+\s*\+?=\s*([a-zA-Z0-9_-]+)\.o', line)
        if m_obj:
            targets.append(m_obj.group(1))
        m_root = re.search(r'(?<!-D)(?<!-)\b([A-Z0-9_-]+_(?:ROOT|PATH|DIR))\s*(?:\?=|:=|\+=|=)', line)
        if m_root:
            candidate = m_root.group(1)
            if (candidate != "KERNEL_ROOT" and 
                "_INC_" not in candidate and 
                "DATARMNET" not in candidate and 
                "RMNET_CORE" not in candidate):
                root_var = candidate
    return targets, root_var, variables

def parse_makefile_dependencies(filepath, platforms=None):
    deps = []
    lines, variables = get_active_makefile_lines(filepath, platforms)
    for line in lines:
        substituted_line = evaluate_expression(line, variables, os.path.dirname(filepath))
        matches = re.findall(r'\bKBUILD_EXTRA_SYMBOLS\s*(?:\+?=|:=)\s*.*?(?:\.\./|/)([^/]+)/Module\.symvers', substituted_line)
        for m in matches:
            if m not in deps:
                deps.append(m)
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
            if not is_generic and (f.endswith('.conf') or f.endswith('.mk')):
                if platforms and not any(p in name_lower for p in platforms):
                    continue
                
            if f in ('Makefile', 'Kbuild') or f.endswith('.mk') or f.endswith('.conf'):
                filepath = os.path.join(root, f)
                lines, variables = get_active_makefile_lines(filepath, platforms)
                for line in lines:
                    m_kbuild = re.search(r'\bKBUILD_OPTIONS\s*(?:\?=|:=|\+=|=)\s*(.*)', line)
                    if m_kbuild:
                        opt_str = evaluate_expression(m_kbuild.group(1).strip(), variables, root)
                        for key, val in re.findall(r'\b([a-zA-Z0-9_-]+)=(\S+)', opt_str):
                            if '$(' in val or ')' in val:
                                continue
                            if key == 'KBUILD_EXTRA_SYMBOLS':
                                continue
                            if key.endswith('_ROOT') or key.endswith('_PATH') or key.endswith('_DIR'):
                                continue
                            if (val.startswith('\\"') and val.endswith('\\"')) or (val.startswith('\\\'') and val.endswith('\\\'')):
                                pass
                            else:
                                val = val.strip('"\'')
                            configs[key] = val
                        continue
                    
                    m_direct = re.search(r'^\s*(?:export\s+)?\b(CONFIG_[A-Z0-9_-]+|MODNAME)\s*(?:\?=|:=|\+=|=)\s*(\S+)', line)
                    if m_direct:
                        key = m_direct.group(1)
                        val = evaluate_expression(m_direct.group(2), variables, root)
                        if '$(' in val or ')' in val:
                            continue
                        if key == 'KBUILD_EXTRA_SYMBOLS':
                            continue
                        if key.endswith('_ROOT') or key.endswith('_PATH') or key.endswith('_DIR'):
                            continue
                        if (val.startswith('\\"') and val.endswith('\\"')) or (val.startswith('\\\'') and val.endswith('\\\'')):
                            pass
                        else:
                            val = val.strip('"\'')
                        configs[key] = val
    return configs

def get_rollup_path(rel_path, oot_dir):
    parts = rel_path.split('/')
    for i in range(1, len(parts) + 1):
        ancestor = '/'.join(parts[:i])
        ancestor_full = os.path.join(os.path.dirname(oot_dir.rstrip('/')), ancestor)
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

def update_build_env(new_dlkm_sources_lines):
    paths = [
        os.path.join(os.getcwd(), 'build.env'),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'build.env')
    ]
    env_file = None
    for p in paths:
        if os.path.isfile(p):
            env_file = p
            break
            
    if not env_file:
        print("Error: build.env not found to update.", file=sys.stderr)
        return
        
    try:
        with open(env_file, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
            
        pattern = r'(DLKM_SOURCES\s*=\s*\()(.*?)(\))'
        new_content = "\n" + "\n".join(new_dlkm_sources_lines) + "\n"
        
        updated, count = re.subn(pattern, r'\1' + new_content + r'\3', content, flags=re.DOTALL)
        if count > 0:
            with open(env_file, 'w', encoding='utf-8') as f:
                f.write(updated)
            print(f"\n[+] Successfully updated {os.path.basename(env_file)} with the latest DLKM_SOURCES!", file=sys.stderr)
        else:
            print("Error: Could not locate DLKM_SOURCES block in build.env.", file=sys.stderr)
    except Exception as e:
        print(f"Error updating build.env: {e}", file=sys.stderr)

def extract_platforms_from_bzl(device_name):
    candidates = []
    if not device_name:
        return candidates
        
    search_roots = [os.getcwd(), os.path.dirname(os.path.abspath(__file__))]
    
    device_bzl = None
    for root_dir in search_roots:
        possible_paths = [
            os.path.join(root_dir, "kernel", f"{device_name}.bzl"),
            os.path.join(root_dir, f"{device_name}.bzl")
        ]
        for p in possible_paths:
            if os.path.isfile(p):
                device_bzl = p
                break
        if device_bzl:
            break
            
    if not device_bzl:
        for root_dir in search_roots:
            if os.path.isdir(root_dir):
                for r, dirs, files in os.walk(root_dir):
                    if f"{device_name}.bzl" in files:
                        device_bzl = os.path.join(r, f"{device_name}.bzl")
                        break
            if device_bzl:
                break
                
    if device_bzl:
        try:
            device_dir = os.path.dirname(device_bzl)
            with open(device_bzl, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                
            m_target = re.search(r'\btarget_name\s*=\s*["\']([^"\']+)["\']', content)
            if m_target:
                candidates.append(m_target.group(1).lower())
                
            loads = re.findall(r'load\(\s*":([^"]+)\.bzl"', content)
            loads += re.findall(r"load\(\s*':([^']+)\.bzl'", content)
            
            for load_name in loads:
                candidates.append(load_name.lower())
                load_path = os.path.join(device_dir, f"{load_name}.bzl")
                if os.path.isfile(load_path):
                    try:
                        with open(load_path, 'r', encoding='utf-8', errors='ignore') as lf:
                            lcontent = lf.read()
                        m_arch = re.search(r'\btarget_arch\s*=\s*["\']([^"\']+)["\']', lcontent)
                        if m_arch:
                            candidates.append(m_arch.group(1).lower())
                    except Exception:
                        pass
        except Exception:
            pass
            
    return candidates

def main():
    update_env = False
    if "--update-env" in sys.argv:
        update_env = True
        sys.argv.remove("--update-env")

    if len(sys.argv) < 3:
        print("Usage: python3 gen_dlkm_sources.py <oot_modules_dir> <modules_list_file> [platform1 platform2 ...]")
        sys.exit(1)
        
    oot_dir = sys.argv[1]
    modules_file = sys.argv[2]
    
    platforms = [p.lower() for p in sys.argv[3:]]
    if not platforms:
        env_vars = parse_build_env()
        target_env = os.environ.get("TARGET_PLATFORMS") or env_vars.get("TARGET_PLATFORMS", "")
        if target_env:
            platforms.extend([p.strip().lower() for p in re.split(r'[,\s]+', target_env) if p.strip()])
            
        device_env = os.environ.get("DEVICE_NAME") or env_vars.get("DEVICE_NAME", "")
        if device_env:
            dev_clean = device_env.strip().lower()
            platforms.append(dev_clean)
            
            # Dynamically extract platform & architecture candidates from Bazel config .bzl files!
            bzl_platforms = extract_platforms_from_bzl(dev_clean)
            for bp in bzl_platforms:
                if bp not in platforms:
                    platforms.append(bp)
            
        extra_flags = os.environ.get("EXTRA_KBUILD_FLAGS") or env_vars.get("EXTRA_KBUILD_FLAGS", "")
        if extra_flags:
            matches = re.findall(r'\bCONFIG_(?:ARCH|SOC)_([A-Za-z0-9_-]+)\s*=\s*y\b', extra_flags)
            if matches:
                platforms.extend([m.lower() for m in matches])

        # Dynamically extract target platform/SoC candidates from DEFCONFIG filenames directly
        defconfig_val = os.environ.get("DEFCONFIG") or env_vars.get("DEFCONFIG", "")
        if defconfig_val:
            for cfg in defconfig_val.split():
                base = os.path.basename(cfg)
                clean = base.replace('.config', '').replace('_defconfig', '').replace('_perf', '').strip()
                if clean:
                    for part in re.split(r'[_-]+', clean.lower()):
                        if part and part != "gki" and part not in platforms:
                            platforms.append(part)

        seen = set()
        platforms = [x for x in platforms if not (x in seen or seen.add(x))]
    
    if not os.path.isdir(oot_dir):
        print(f"Error: Directory {oot_dir} not found.")
        sys.exit(1)
        
    if not os.path.isfile(modules_file):
        print(f"Error: File {modules_file} not found.")
        sys.exit(1)
        
    wanted_modules = set()
    with open(modules_file, 'r') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            name = os.path.basename(line)
            if name.endswith('.ko'):
                name = name[:-3]
            wanted_modules.add(name.replace('-', '_'))
            
    mapping = {}
    path_dependencies = {}
    scanned_path_to_root_var = {}
    scanned_path_variables = {}
    
    for root, dirs, files in os.walk(oot_dir):
        targets = []
        root_var = None
        deps = []
        accumulated_vars = {}
        
        for f in files:
            if f in ('Makefile', 'Kbuild'):
                makefile_path = os.path.join(root, f)
                t, rv, vars_tbl = parse_makefile_targets(makefile_path, platforms)
                targets.extend(t)
                if rv and not root_var:
                    root_var = rv
                accumulated_vars.update(vars_tbl)
                
                d = parse_makefile_dependencies(makefile_path, platforms)
                for dep in d:
                    if dep not in deps:
                        deps.append(dep)
            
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
                cur_root_var = root_var
                if not cur_root_var:
                    parent_makefile = os.path.join(os.path.dirname(root), 'Makefile')
                    if os.path.isfile(parent_makefile):
                        _, p_root, _ = parse_makefile_targets(parent_makefile, platforms)
                        cur_root_var = p_root
                        
                if not cur_root_var:
                    folder_name = os.path.basename(root)
                    if folder_name.endswith('-driver') or folder_name.endswith('-kernel') or folder_name.endswith('-modules'):
                        clean_folder = folder_name.replace('-driver', '').replace('-kernel', '').replace('-modules', '').upper()
                        cur_root_var = f"{clean_folder}_ROOT"
                    else:
                        cur_root_var = ""
                        
                mapping[t_clean] = (rel_path, cur_root_var)
            scanned_path_to_root_var[rel_path] = cur_root_var
            scanned_path_variables[rel_path] = accumulated_vars
                
    found_paths = set()
    path_to_root_var = {}
    not_found_modules = set()
    
    for mod in wanted_modules:
        path = None
        root_var = None
        if mod in mapping:
            path, root_var = mapping[mod]
        else:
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
            
    edges = {}
    for path in found_paths:
        edges[path] = []
        accumulated_deps = []
        for sub_path, sub_deps in path_dependencies.items():
            if sub_path == path or get_rollup_path(sub_path, oot_dir) == path:
                for dep in sub_deps:
                    if dep not in accumulated_deps:
                        accumulated_deps.append(dep)
                        
        for dep in accumulated_deps:
            for other_path in found_paths:
                if other_path != path and dep in other_path.split('/'):
                    edges[path].append(other_path)
                    
    sorted_found_paths = topological_sort(found_paths, edges)
    
    print("\n# --- Automatically Generated DLKM_SOURCES ---")
    print("DLKM_SOURCES=(")
    new_dlkm_lines = []
    for path in sorted_found_paths:
        root_var = path_to_root_var[path]
        path_vars = scanned_path_variables.get(path, {})
        if root_var and root_var in path_vars:
            val = path_vars[root_var].strip()
            if val and (val.startswith('.') or not val.startswith('/')):
                src_path = os.path.join(os.path.dirname(oot_dir), path)
                full_override_path = os.path.join(src_path, val)
                if os.path.isdir(full_override_path):
                    root_var = f"{root_var}={val}"
                
        configs = scan_directory_configs(os.path.join(os.path.dirname(oot_dir), path), platforms)
        
        if 'MODNAME' not in configs:
            matched_targets = [
                t for t, (p, rv) in mapping.items() 
                if get_rollup_path(p, oot_dir) == path and '{' not in t and '}' not in t
            ]
            wanted_matched = [t for t in wanted_modules if t in matched_targets]
            if wanted_matched:
                configs['MODNAME'] = sorted(wanted_matched)[0]
            elif matched_targets:
                configs['MODNAME'] = sorted(matched_targets)[0]
                
        config_opts = " ".join(f"{k}={v}" for k, v in sorted(configs.items()))
        if config_opts:
            line = f'    "{path}:{root_var}:{config_opts}"'
        else:
            line = f'    "{path}:{root_var}"'
        
        new_dlkm_lines.append(line)
        print(line)
    print(")")
    
    if update_env:
        update_build_env(new_dlkm_lines)
    
    if not_found_modules:
        print("\n# --- Modules Not Found in OOT Source Scan (In-Tree / GKI) ---")
        for mod in sorted(not_found_modules):
            print(f'# "{mod}.ko" not found in OOT source scan')

if __name__ == '__main__':
    main()
