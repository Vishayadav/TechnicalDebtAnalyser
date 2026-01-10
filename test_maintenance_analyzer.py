import os
import re
from typing import Dict, Any, List, Tuple, Optional
from datetime import datetime, timedelta
import git

def find_test_file_for_source(source_file: str, all_files: List[str]) -> Optional[str]:
    """
    Finds the corresponding test file for a given source file using common patterns.
    
    Patterns:
    - test_*.py for source.py
    - *_test.py for source.py
    - /tests/ directory structure
    - /spec/ directory structure
    - Same name in test directory
    """
    source_base = os.path.basename(source_file)
    source_dir = os.path.dirname(source_file)
    source_name, source_ext = os.path.splitext(source_base)
    
    # Skip if source file is already a test file
    if 'test' in source_base.lower() or 'spec' in source_base.lower():
        return None
    
    # Common test file patterns
    test_patterns = [
        f"test_{source_base}",  # test_source.py
        f"{source_name}_test{source_ext}",  # source_test.py
        f"{source_name}Test{source_ext}",  # sourceTest.py (Java)
        f"{source_name}.spec{source_ext}",  # source.spec.py
    ]
    
    # Check for test files in same directory
    for pattern in test_patterns:
        test_file = os.path.join(source_dir, pattern)
        if test_file in all_files:
            return test_file
    
    # Check for test files in test directories (parallel structure)
    test_dirs = ['tests', 'test', 'spec', 'specs', '__tests__']
    for test_dir in test_dirs:
        # Check if test directory exists in same parent
        parent_dir = os.path.dirname(source_dir) if source_dir else ''
        test_path = os.path.join(parent_dir, test_dir, source_base)
        if test_path in all_files:
            return test_path
        
        # Check with test_ prefix in test directory
        for pattern in test_patterns:
            test_path = os.path.join(parent_dir, test_dir, pattern)
            if test_path in all_files:
                return test_path
        
        # Check same directory structure but in test folder
        if source_dir:
            relative_dir = source_dir
            test_path = os.path.join(parent_dir, test_dir, relative_dir, source_base)
            if test_path in all_files:
                return test_path
    
    return None

def get_file_churn_from_history(repo_path: str, file_path: str, all_file_data: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Get churn metrics for a file from all_file_data or calculate from git history."""
    if file_path in all_file_data:
        file_data = all_file_data[file_path]
        return {
            'commit_count': file_data.get('commit_count', 0),
            'lines_added': file_data.get('lines_added', 0),
            'lines_removed': file_data.get('lines_removed', 0),
            'churn': file_data.get('lines_added', 0) + file_data.get('lines_removed', 0)
        }
    return {'commit_count': 0, 'lines_added': 0, 'lines_removed': 0, 'churn': 0}

def get_last_change_commit_info(repo_path: str, file_path: str) -> Optional[Dict[str, Any]]:
    """Get information about the last commit that modified a file."""
    try:
        repo = git.Repo(repo_path)
        abs_file_path = os.path.join(repo_path, file_path)
        
        if not os.path.exists(abs_file_path):
            return None
        
        try:
            commits = list(repo.iter_commits(paths=file_path, max_count=1))
            if commits:
                commit = commits[0]
                return {
                    'commit_hash': commit.hexsha[:8],
                    'author': commit.author.name,
                    'date': commit.committed_datetime,
                    'message': commit.message.split('\n')[0][:50]
                }
        except Exception:
            return None
    except Exception:
        return None
    
    return None

def calculate_test_change_lag(repo_path: str, source_file: str, test_file: str, all_file_data: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """
    Calculate the lag between source file changes and test file updates.
    Returns average lag in days and commit count difference.
    """
    try:
        repo = git.Repo(repo_path)
        
        # Get all commits for source file
        source_commits = list(repo.iter_commits(paths=source_file, reverse=True))
        test_commits = list(repo.iter_commits(paths=test_file, reverse=True)) if test_file else []
        
        if not source_commits:
            return {'average_lag_days': 0, 'max_lag_days': 0, 'average_lag_commits': 0, 'test_commits_count': 0}
        
        # Build test commit dates dict for quick lookup
        test_commit_dates = {c.hexsha: c.committed_datetime for c in test_commits}
        all_test_commit_dates = sorted([c.committed_datetime for c in test_commits], reverse=True)
        
        lags_days = []
        lags_commits = []
        
        # For each source commit, find the nearest subsequent test commit
        for i, source_commit in enumerate(source_commits):
            source_date = source_commit.committed_datetime
            
            # Find the next test commit after this source commit
            next_test_date = None
            for test_date in all_test_commit_dates:
                if test_date > source_date:
                    next_test_date = test_date
                    break
            
            if next_test_date:
                lag_days = (next_test_date - source_date).days
                lags_days.append(lag_days)
                
                # Count commits between source and test (approximate)
                commits_between = sum(1 for tc in test_commits if source_date < tc.committed_datetime <= next_test_date)
                lags_commits.append(commits_between)
        
        if lags_days:
            avg_lag_days = sum(lags_days) / len(lags_days)
            max_lag_days = max(lags_days)
            avg_lag_commits = sum(lags_commits) / len(lags_commits) if lags_commits else 0
        else:
            # No matching test commits found
            avg_lag_days = 999  # High value to indicate no test updates
            max_lag_days = 999
            avg_lag_commits = len(source_commits)
        
        return {
            'average_lag_days': avg_lag_days,
            'max_lag_days': max_lag_days,
            'average_lag_commits': avg_lag_commits,
            'test_commits_count': len(test_commits),
            'source_commits_count': len(source_commits)
        }
    except Exception:
        return {'average_lag_days': 0, 'max_lag_days': 0, 'average_lag_commits': 0, 'test_commits_count': 0}

def analyze_untested_high_churn_files(repo_path: str, all_file_data: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Feature 1: Untested High-Churn Files
    Identify source files that change frequently but do not have corresponding test updates.
    """
    findings: List[Dict[str, Any]] = []
    
    # Get all file paths
    all_files = list(all_file_data.keys())
    
    # Filter source files (exclude test files, config, etc.)
    CODE_EXTENSIONS = ('.py', '.js', '.ts', '.java', '.cs', '.php', '.rb', '.go', '.rs', '.cpp', '.c', '.h', '.kt')
    TEST_KEYWORDS = ['test', 'spec', '__tests__']
    
    source_files = []
    for file_path in all_files:
        if not any(file_path.endswith(ext) for ext in CODE_EXTENSIONS):
            continue
        if any(keyword in file_path.lower() for keyword in TEST_KEYWORDS):
            continue
        if os.path.basename(file_path).startswith('.'):
            continue
        source_files.append(file_path)
    
    # Calculate churn statistics
    churn_values = []
    for file_path in source_files:
        churn_data = get_file_churn_from_history(repo_path, file_path, all_file_data)
        churn_values.append(churn_data['churn'])
    
    avg_churn = sum(churn_values) / len(churn_values) if churn_values else 0
    high_churn_threshold = max(avg_churn * 1.5, 50)  # At least 50 lines or 1.5x average
    
    # Analyze each source file
    for source_file in source_files:
        churn_data = get_file_churn_from_history(repo_path, source_file, all_file_data)
        source_churn = churn_data['churn']
        commit_count = churn_data['commit_count']
        
        # Only consider high-churn files
        if source_churn < high_churn_threshold and commit_count < 5:
            continue
        
        # Find corresponding test file
        test_file = find_test_file_for_source(source_file, all_files)
        test_file_exists = test_file is not None
        
        # Get test file churn
        test_churn = 0
        if test_file:
            test_churn_data = get_file_churn_from_history(repo_path, test_file, all_file_data)
            test_churn = test_churn_data['churn']
        
        # Calculate risk level
        risk_level = 'Low'
        if not test_file_exists:
            if source_churn > high_churn_threshold * 2:
                risk_level = 'High'
            elif source_churn > high_churn_threshold:
                risk_level = 'Medium'
        elif test_churn == 0 and source_churn > high_churn_threshold:
            risk_level = 'High'  # Test exists but never updated
        elif test_churn < source_churn * 0.3:  # Test churn is less than 30% of source churn
            risk_level = 'Medium'
        
        # Only include if there's a risk (high-churn files without tests or with low test activity)
        # Since we already filtered for high-churn files, include all that meet criteria
        if risk_level != 'Low':
            findings.append({
                'source_file': source_file,
                'source_churn': source_churn,
                'source_commits': commit_count,
                'test_file_exists': 'Yes' if test_file_exists else 'No',
                'test_file': test_file or 'N/A',
                'test_churn': test_churn,
                'risk_level': risk_level
            })
        elif not test_file_exists and source_churn > 0:  # Also include files without tests that have some churn
            findings.append({
                'source_file': source_file,
                'source_churn': source_churn,
                'source_commits': commit_count,
                'test_file_exists': 'No',
                'test_file': 'N/A',
                'test_churn': 0,
                'risk_level': 'Medium'  # Default to Medium if no test file exists
            })
    
    # Sort by risk level and source churn
    risk_order = {'High': 3, 'Medium': 2, 'Low': 1}
    findings.sort(key=lambda x: (risk_order.get(x['risk_level'], 0), -x['source_churn']), reverse=True)
    
    return findings

def analyze_test_change_lag(repo_path: str, all_file_data: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Feature 2: Test Change Lag
    Measure the delay between source code changes and corresponding test updates.
    """
    findings: List[Dict[str, Any]] = []
    
    all_files = list(all_file_data.keys())
    CODE_EXTENSIONS = ('.py', '.js', '.ts', '.java', '.cs', '.php', '.rb', '.go', '.rs', '.cpp', '.c', '.h', '.kt')
    TEST_KEYWORDS = ['test', 'spec', '__tests__']
    
    source_files = []
    for file_path in all_files:
        if not any(file_path.endswith(ext) for ext in CODE_EXTENSIONS):
            continue
        if any(keyword in file_path.lower() for keyword in TEST_KEYWORDS):
            continue
        if os.path.basename(file_path).startswith('.'):
            continue
        
        # Only analyze files that have been changed
        churn_data = get_file_churn_from_history(repo_path, file_path, all_file_data)
        if churn_data['commit_count'] == 0:
            continue
        
        source_files.append(file_path)
    
    for source_file in source_files:
        test_file = find_test_file_for_source(source_file, all_files)
        
        if not test_file:
            continue  # Skip if no test file exists (covered by Feature 1)
        
        # Calculate lag
        lag_data = calculate_test_change_lag(repo_path, source_file, test_file, all_file_data)
        
        # Get last change info
        source_last_change = get_last_change_commit_info(repo_path, source_file)
        test_last_change = get_last_change_commit_info(repo_path, test_file)
        
        avg_lag_days = lag_data['average_lag_days']
        avg_lag_commits = lag_data['average_lag_commits']
        
        # Determine risk level
        risk_level = 'Low'
        if avg_lag_days >= 999:  # No test updates found
            risk_level = 'High'
        elif isinstance(avg_lag_days, (int, float)) and avg_lag_days > 30:  # More than 30 days
            risk_level = 'High'
        elif isinstance(avg_lag_days, (int, float)) and avg_lag_days > 7:  # More than 7 days
            risk_level = 'Medium'
        elif isinstance(avg_lag_commits, (int, float)) and avg_lag_commits > 5:  # Many commits before test update
            risk_level = 'Medium'
        
        findings.append({
            'source_file': source_file,
            'test_file': test_file,
            'last_source_change': source_last_change['date'].strftime('%Y-%m-%d') if source_last_change and source_last_change.get('date') else 'Unknown',
            'last_test_change': test_last_change['date'].strftime('%Y-%m-%d') if test_last_change and test_last_change.get('date') else 'Unknown',
            'average_lag_days': round(avg_lag_days, 1) if isinstance(avg_lag_days, (int, float)) and avg_lag_days < 999 else 'N/A',
            'average_lag_commits': round(avg_lag_commits, 1) if isinstance(avg_lag_commits, (int, float)) and avg_lag_commits < 1000 else 'N/A',
            'risk_level': risk_level
        })
    
    # Sort by risk level and lag
    risk_order = {'High': 3, 'Medium': 2, 'Low': 1}
    findings.sort(key=lambda x: (
        risk_order.get(x['risk_level'], 0), 
        float(x['average_lag_days']) if isinstance(x['average_lag_days'], (int, float)) else (999 if x['average_lag_days'] == 'N/A' else 0)
    ), reverse=True)
    
    return findings

def analyze_test_staleness(repo_path: str, all_file_data: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Feature 3: Test Staleness Score
    Detect tests that exist but are not updated while their source files continue to change.
    """
    findings: List[Dict[str, Any]] = []
    
    all_files = list(all_file_data.keys())
    CODE_EXTENSIONS = ('.py', '.js', '.ts', '.java', '.cs', '.php', '.rb', '.go', '.rs', '.cpp', '.c', '.h', '.kt')
    TEST_KEYWORDS = ['test', 'spec', '__tests__']
    
    # Find all test files
    test_files = []
    for file_path in all_files:
        if not any(file_path.endswith(ext) for ext in CODE_EXTENSIONS):
            continue
        if any(keyword in file_path.lower() for keyword in TEST_KEYWORDS):
            test_files.append(file_path)
    
    # Build reverse mapping: test file -> source file
    source_files = []
    for file_path in all_files:
        if not any(file_path.endswith(ext) for ext in CODE_EXTENSIONS):
            continue
        if any(keyword in file_path.lower() for keyword in TEST_KEYWORDS):
            continue
        if os.path.basename(file_path).startswith('.'):
            continue
        source_files.append(file_path)
    
    for test_file in test_files:
        # Try to find corresponding source file
        # Reverse the test file patterns
        test_base = os.path.basename(test_file)
        test_dir = os.path.dirname(test_file)
        
        # Extract source name from test patterns
        source_candidates = []
        if test_base.startswith('test_'):
            source_name = test_base[5:]  # Remove 'test_' prefix
            source_candidates.append(source_name)
        if test_base.endswith('_test.py') or test_base.endswith('_test.js'):
            source_name = test_base.replace('_test', '')
            source_candidates.append(source_name)
        
        # Also check if test is in test directory, look for source in parallel location
        related_source = None
        for candidate in source_candidates:
            # Check same directory
            candidate_path = os.path.join(test_dir, candidate)
            if candidate_path in source_files:
                related_source = candidate_path
                break
            
            # Check parent directory (if test is in tests/ subdirectory)
            parent_dir = os.path.dirname(test_dir)
            candidate_path = os.path.join(parent_dir, candidate)
            if candidate_path in source_files:
                related_source = candidate_path
                break
        
        # If no direct match, try to find by similar name (heuristic)
        if not related_source:
            test_name_no_ext = os.path.splitext(test_base)[0]
            for src_file in source_files:
                src_base = os.path.basename(src_file)
                src_name_no_ext = os.path.splitext(src_base)[0]
                
                # Check if names are similar (one contains the other)
                if (src_name_no_ext.lower() in test_name_no_ext.lower() or 
                    test_name_no_ext.lower().replace('test', '').replace('_', '').replace('-', '') in src_name_no_ext.lower()):
                    related_source = src_file
                    break
        
        if not related_source:
            continue  # Can't find related source
        
        # Get test file last change
        test_last_change = get_last_change_commit_info(repo_path, test_file)
        if not test_last_change or not test_last_change.get('date'):
            continue
        
        test_date = test_last_change['date']
        days_since_test_update = (datetime.now() - test_date).days
        
        # Get source file churn (recent activity)
        source_churn_data = get_file_churn_from_history(repo_path, related_source, all_file_data)
        source_churn = source_churn_data['churn']
        source_commits = source_churn_data['commit_count']
        
        # Calculate staleness score
        # Higher score = more stale (longer since test update + more source changes)
        staleness_score = (days_since_test_update * 0.1) + (source_churn * 0.01) + (source_commits * 2)
        
        # Determine risk level
        risk_level = 'Low'
        if days_since_test_update > 90 and source_commits > 5:
            risk_level = 'High'
        elif days_since_test_update > 30 and source_commits > 3:
            risk_level = 'High'
        elif days_since_test_update > 60 or (source_commits > 3 and days_since_test_update > 14):
            risk_level = 'Medium'
        
        findings.append({
            'test_file': test_file,
            'related_source_file': related_source,
            'days_since_test_update': days_since_test_update,
            'source_churn': source_churn,
            'source_commits': source_commits,
            'staleness_score': round(staleness_score, 2),
            'risk_level': risk_level
        })
    
    # Sort by staleness score and risk level
    risk_order = {'High': 3, 'Medium': 2, 'Low': 1}
    findings.sort(key=lambda x: (risk_order.get(x['risk_level'], 0), -x['staleness_score']), reverse=True)
    
    return findings

