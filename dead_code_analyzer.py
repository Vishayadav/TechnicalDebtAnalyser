import os
import re
from typing import Dict, Any, List, Set
from datetime import datetime, timedelta

def detect_dead_code(repo_path: str, all_file_data: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Detects potentially unused/dead code files.
    
    Criteria:
    - Files that haven't changed in a long time (based on commit count = 0 or very low)
    - Files that are not imported/referenced anywhere in the codebase
    - Files with low or zero fan-in (nothing depends on them)
    
    Returns list of potentially unused files with details.
    """
    findings: List[Dict[str, Any]] = []
    
    # File extensions to analyze
    CODE_EXTENSIONS = ('.py', '.js', '.ts', '.java', '.cs', '.php', '.rb', '.go', '.rs', '.cpp', '.c', '.h', '.kt')
    
    # Build import/reference map
    import_patterns = {
        '.py': [r'from\s+([\w\.]+)\s+import', r'import\s+([\w\.]+)'],
        '.js': [r'import\s+.*from\s+[\'"]([^\'"]+)[\'"]', r'require\([\'"]([^\'"]+)[\'"]\)'],
        '.ts': [r'import\s+.*from\s+[\'"]([^\'"]+)[\'"]', r'require\([\'"]([^\'"]+)[\'"]\)'],
        '.java': [r'import\s+([\w\.]+)'],
        '.cs': [r'using\s+([\w\.]+)'],
        '.php': [r'require\s+[\'"]([^\'"]+)[\'"]', r'include\s+[\'"]([^\'"]+)[\'"]', r'use\s+([\\\w]+)'],
        '.rb': [r'require\s+[\'"]([^\'"]+)[\'"]', r'require_relative\s+[\'"]([^\'"]+)[\'"]'],
        '.go': [r'import\s+[\'"]([^\'"]+)[\'"]'],
    }
    
    # Get all file paths that exist in the repo
    all_repo_files: Set[str] = set()
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in ['.git', 'node_modules', '__pycache__', 'venv', '.venv', 'target', 'dist', 'build', 'bin', 'obj']]
        for file_name in files:
            if file_name.endswith(CODE_EXTENSIONS):
                file_path = os.path.join(root, file_name)
                relative_path = os.path.relpath(file_path, repo_path)
                all_repo_files.add(relative_path)
    
    # Build reference map - which files are imported/referenced
    referenced_files: Set[str] = set()
    
    for file_path in all_repo_files:
        try:
            ext = os.path.splitext(file_path)[1]
            if ext not in import_patterns:
                continue
            
            abs_path = os.path.join(repo_path, file_path)
            if not os.path.exists(abs_path):
                continue
            
            with open(abs_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            # Extract all imports/references
            for pattern in import_patterns[ext]:
                matches = re.findall(pattern, content, re.MULTILINE)
                for match in matches:
                    if isinstance(match, tuple):
                        match = match[0] if match[0] else (match[1] if len(match) > 1 else '')
                    
                    # Try to resolve to actual file path
                    # Simple heuristic: check if any file path contains this import
                    for repo_file in all_repo_files:
                        # Convert import to potential file path
                        import_path = match.replace('.', os.sep)
                        
                        # Check various possibilities
                        if import_path in repo_file or os.path.basename(repo_file).replace(ext, '') == match.split('.')[-1]:
                            referenced_files.add(repo_file)
                            break
        except Exception:
            continue
    
    # Analyze files from all_file_data
    for file_path, file_data in all_file_data.items():
        if not isinstance(file_data, dict):
            continue
        
        # Skip non-code files
        if not any(file_path.endswith(ext) for ext in CODE_EXTENSIONS):
            continue
        
        # Skip test files (they're often not imported but are still useful)
        if 'test' in file_path.lower() or 'spec' in file_path.lower():
            continue
        
        # Skip entry points (main files, app.py, index.js, etc.)
        entry_point_patterns = [r'__main__\.py', r'main\.(py|js|ts|java|cs)', r'app\.(py|js|ts|java|cs)', r'index\.(js|ts|html)', r'Application\.(java|cs)']
        if any(re.search(pattern, file_path, re.IGNORECASE) for pattern in entry_point_patterns):
            continue
        
        commit_count = file_data.get('commit_count', 0)
        fan_in = file_data.get('fan_in', 0)
        loc = file_data.get('loc', 0)
        
        # Criteria for dead code detection
        is_unused = False
        indicators = []
        
        # 1. Low/zero commit count (hasn't changed recently)
        if commit_count == 0:
            indicators.append('No git history (new file or never committed)')
            is_unused = True
        elif commit_count <= 1 and loc > 50:  # Large file with only 1 commit might be unused
            indicators.append(f'Very low commit count: {commit_count}')
            is_unused = True
        
        # 2. Zero fan-in (nothing imports/references this file)
        if fan_in == 0:
            indicators.append('Zero dependencies (fan-in = 0)')
            is_unused = True
        
        # 3. Not in referenced_files set
        if file_path not in referenced_files:
            indicators.append('Not imported/referenced in codebase')
            is_unused = True
        
        # 4. Low LOC but still exists (might be leftover)
        if loc > 0 and loc < 20 and commit_count == 0:
            indicators.append('Very small file with no history')
            is_unused = True
        
        if is_unused and indicators:
            # Calculate risk level
            risk_level = 'Medium'
            if commit_count == 0 and fan_in == 0:
                risk_level = 'High'
            elif commit_count > 0 and fan_in == 0:
                risk_level = 'Medium'
            elif commit_count == 0 and fan_in > 0:
                risk_level = 'Low'  # Might be imported but not tracked
            
            findings.append({
                'file_path': file_path,
                'loc': loc,
                'commit_count': commit_count,
                'fan_in': fan_in,
                'risk_level': risk_level,
                'indicators': '; '.join(indicators),
                'last_modified': 'Unknown'  # Would need git log for actual date
            })
    
    # Also check files that exist but aren't in all_file_data (might be ignored or new)
    analyzed_files = set(all_file_data.keys())
    unanalyzed_files = all_repo_files - analyzed_files
    
    for file_path in unanalyzed_files:
        # Skip test files and entry points
        if 'test' in file_path.lower() or 'spec' in file_path.lower():
            continue
        
        entry_point_patterns = [r'__main__\.py', r'main\.(py|js|ts|java|cs)', r'app\.(py|js|ts)', r'index\.(js|ts|html)']
        if any(re.search(pattern, file_path, re.IGNORECASE) for pattern in entry_point_patterns):
            continue
        
        # Check if file is referenced
        if file_path not in referenced_files:
            try:
                abs_path = os.path.join(repo_path, file_path)
                if os.path.exists(abs_path):
                    with open(abs_path, 'r', encoding='utf-8', errors='ignore') as f:
                        loc = len(f.readlines())
                    
                    if loc > 10:  # Non-trivial file
                        findings.append({
                            'file_path': file_path,
                            'loc': loc,
                            'commit_count': 0,  # Unknown - not in git analysis
                            'fan_in': 0,  # Unknown
                            'risk_level': 'Medium',
                            'indicators': 'File exists but not in analysis; Not imported/referenced',
                            'last_modified': 'Unknown'
                        })
            except Exception:
                continue
    
    # Sort by risk level and LOC
    risk_order = {'High': 3, 'Medium': 2, 'Low': 1}
    findings.sort(key=lambda x: (risk_order.get(x['risk_level'], 0), -x.get('loc', 0)), reverse=True)
    
    return findings

