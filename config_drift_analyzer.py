import os
import re
from typing import Dict, Any, List

def detect_config_drift(repo_path: str, all_file_data: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Detects configuration files that have high churn or frequent changes,
    indicating potential configuration drift issues.
    
    Detects:
    - .env files
    - config/*.yml, config/*.yaml
    - settings.py, config.py
    - application.properties
    - Other common config files
    
    Uses churn data from all_file_data to identify high-churn config files.
    """
    findings: List[Dict[str, Any]] = []
    
    # Common configuration file patterns
    CONFIG_PATTERNS = [
        r'\.env',
        r'config[\/\\].*\.(yml|yaml|json|properties|conf|ini|toml)',
        r'settings\.py',
        r'config\.py',
        r'application\.properties',
        r'app\.properties',
        r'application\.yml',
        r'application\.yaml',
        r'bootstrap\.yml',
        r'bootstrap\.yaml',
        r'\.config\.(js|ts|json)',
        r'web\.config',
        r'app\.config',
        r'config\.(js|ts)',
        r'environment\.(js|ts|json)',
    ]
    
    # Thresholds for flagging config drift
    HIGH_CHURN_THRESHOLD = 10  # Commits
    RECENT_EDIT_THRESHOLD = 3  # Recent commits (last few commits)
    
    # Build list of config files from all_file_data
    config_files = []
    
    for file_path, file_data in all_file_data.items():
        if not isinstance(file_data, dict):
            continue
        
        # Check if file matches config patterns
        is_config = False
        for pattern in CONFIG_PATTERNS:
            if re.search(pattern, file_path, re.IGNORECASE):
                is_config = True
                break
        
        if is_config:
            commit_count = file_data.get('commit_count', 0)
            lines_added = file_data.get('lines_added', 0)
            lines_removed = file_data.get('lines_removed', 0)
            churn = lines_added + lines_removed
            
            config_files.append({
                'file_path': file_path,
                'commit_count': commit_count,
                'churn': churn,
                'lines_added': lines_added,
                'lines_removed': lines_removed,
                'risk_score': file_data.get('risk_score', 0)
            })
    
    # Calculate statistics to determine thresholds
    if config_files:
        commit_counts = [f['commit_count'] for f in config_files]
        churn_values = [f['churn'] for f in config_files]
        
        avg_commits = sum(commit_counts) / len(commit_counts) if commit_counts else 0
        avg_churn = sum(churn_values) / len(churn_values) if churn_values else 0
        
        # Flag files with above-average churn or high commit count
        for config_file in config_files:
            drift_indicators = []
            risk_level = 'Medium'
            
            # High commit count (frequent changes)
            if config_file['commit_count'] > HIGH_CHURN_THRESHOLD:
                drift_indicators.append(f"High commit count: {config_file['commit_count']}")
                risk_level = 'High'
            elif config_file['commit_count'] > avg_commits * 1.5 and config_file['commit_count'] > 5:
                drift_indicators.append(f"Above-average commits: {config_file['commit_count']}")
            
            # High churn (frequent edits)
            if config_file['churn'] > avg_churn * 2 and config_file['churn'] > 50:
                drift_indicators.append(f"High churn: {config_file['churn']} lines changed")
                if risk_level != 'High':
                    risk_level = 'Medium'
            
            # Recent high activity (if we had access to commit dates, but using commit count as proxy)
            if config_file['commit_count'] >= RECENT_EDIT_THRESHOLD:
                drift_indicators.append("Recent frequent edits")
            
            if drift_indicators:
                findings.append({
                    'file_path': config_file['file_path'],
                    'commit_count': config_file['commit_count'],
                    'total_churn': config_file['churn'],
                    'risk_level': risk_level,
                    'drift_indicators': '; '.join(drift_indicators),
                    'description': f"Configuration file with {config_file['commit_count']} commits and {config_file['churn']} lines changed"
                })
    
    # Also scan for config files that might not be in all_file_data (e.g., very small files)
    for root, dirs, files in os.walk(repo_path):
        # Skip common directories
        dirs[:] = [d for d in dirs if d not in ['.git', 'node_modules', '__pycache__', 'venv', '.venv', 'target', 'dist', 'build']]
        
        for file_name in files:
            full_path = os.path.join(root, file_name)
            relative_path = os.path.relpath(full_path, repo_path)
            
            # Check if already processed
            if relative_path in [f['file_path'] for f in findings]:
                continue
            
            # Check if matches config pattern
            is_config = False
            for pattern in CONFIG_PATTERNS:
                if re.search(pattern, relative_path, re.IGNORECASE):
                    is_config = True
                    break
            
            if is_config:
                # This file wasn't in the git analysis (might be new or very small)
                # We'll flag it as a config file that should be monitored
                findings.append({
                    'file_path': relative_path,
                    'commit_count': 0,  # Unknown
                    'total_churn': 0,  # Unknown
                    'risk_level': 'Low',
                    'drift_indicators': 'Config file detected (no git history available)',
                    'description': 'Configuration file - monitor for changes'
                })
    
    # Sort by risk level and commit count
    risk_order = {'High': 3, 'Medium': 2, 'Low': 1}
    findings.sort(key=lambda x: (risk_order.get(x['risk_level'], 0), x.get('commit_count', 0)), reverse=True)
    
    return findings

