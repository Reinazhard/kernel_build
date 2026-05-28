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
                line = line.strip()
                # Find obj-m += name.o
                m_obj = re.search(r'obj-m\s*\+?=\s*([a-zA-Z0-9_-]+)\.o', line)
                if m_obj:
                    targets.append(m_obj.group(1))
                
                # Find ROOT or PATH variables: VARIABLE_ROOT ?= ... or VARIABLE_ROOT = ...
                m_root = re.search(r'\b([A-Z0-9_-]+_(?:ROOT|PATH))\s*(?:\?|=)', line)
                if m_root:
                    root_var = m_root.group(1)
    except Exception:
        pass
    return targets, root_var

def parse_makefile_dependencies(filepath):
    deps = []
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            for line in f:
                line = line.strip()
                # Find KBUILD_EXTRA_SYMBOLS=.../<dep_folder>/Module.symvers
                matches = re.findall(r'KBUILD_EXTRA_SYMBOLS\s*\+?=\s*.*?(?:\.\./|/)([^/]+)/Module\.symvers', line)
                for m in matches:
                    if m not in deps:
                        deps.append(m)
    except Exception:
        pass
    return deps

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

def main():
    if len(sys.argv) < 3:
        print("Usage: python3 gen_dlkm_sources.py <oot_modules_dir> <modules_list_file>")
        sys.exit(1)
        
    oot_dir = sys.argv[1]
    modules_file = sys.argv[2]
    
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
    
    for root, dirs, files in os.walk(oot_dir):
        # Check if there is a Makefile or Kbuild
        makefile = None
        for f in files:
            if f in ('Makefile', 'Kbuild'):
                makefile = os.path.join(root, f)
                break
                
        targets = []
        root_var = None
        deps = []
        
        if makefile:
            targets, root_var = parse_makefile_targets(makefile)
            deps = parse_makefile_dependencies(makefile)
            
        # Also parse bzl files in the same directory for rule/macro target names
        for f in files:
            if f.endswith('.bzl'):
                bzl_targets = parse_bzl_targets(os.path.join(root, f))
                targets.extend(bzl_targets)
                
        if targets:
            rel_path = os.path.relpath(root, os.path.dirname(oot_dir))
            path_dependencies[rel_path] = deps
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
            found_paths.add(path)
            path_to_root_var[path] = root_var
        else:
            not_found_modules.add(mod)
            
    # Resolve topological dependency edges between found paths
    edges = {}
    for path in found_paths:
        edges[path] = []
        deps = path_dependencies.get(path, [])
        for dep in deps:
            # Search for another path in found_paths that ends with this dependency suffix
            for other_path in found_paths:
                if other_path != path and (other_path.endswith('/' + dep) or other_path == dep):
                    edges[path].append(other_path)
                    
    # Sort paths topologically based on build dependencies
    sorted_found_paths = topological_sort(found_paths, edges)
    
    # Generate DLKM_SOURCES
    print("\n# --- Automatically Generated DLKM_SOURCES ---")
    print("DLKM_SOURCES=(")
    for path in sorted_found_paths:
        root_var = path_to_root_var[path]
        print(f'    "{path}:{root_var}"')
    print(")")
    
    # Print not found modules at the bottom
    if not_found_modules:
        print("\n# --- Modules Not Found in OOT Source Scan (In-Tree / GKI) ---")
        for mod in sorted(not_found_modules):
            print(f'# "{mod}.ko" not found in OOT source scan')

if __name__ == '__main__':
    main()
