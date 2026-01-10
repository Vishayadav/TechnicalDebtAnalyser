import os
import re
from typing import Dict, Any, List

def detect_unbounded_queries(repo_path: str, all_file_data: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Detects unbounded database queries that could cause performance issues.
    
    Detects:
    - SQL queries without LIMIT or WHERE clauses
    - ORM calls like findAll(), .all() without filters
    - Missing pagination in controllers/services
    
    Returns list of findings with file, line, query snippet, and risk label.
    """
    findings: List[Dict[str, Any]] = []
    
    # Patterns to detect unbounded queries
    SQL_SELECT_PATTERNS = [
        r'SELECT\s+.*?\s+FROM\s+[\w\.]+(?!.*\bWHERE\b)(?!.*\bLIMIT\b)',  # SELECT without WHERE or LIMIT
        r'SELECT\s+.*?\s+FROM\s+[\w\.]+\s+WHERE.*(?!.*\bLIMIT\b)',  # SELECT with WHERE but no LIMIT
    ]
    
    ORM_PATTERNS = [
        # Python ORMs
        r'\.find_all\(\)',  # SQLAlchemy-like
        r'\.all\(\)',  # Django ORM, SQLAlchemy
        r'\.filter\(\)\.all\(\)',  # Should be fine if has filter, but we check for filter emptiness
        r'Model\.objects\.all\(\)',  # Django ORM
        r'query\.all\(\)',  # SQLAlchemy
        r'\.find\(\)',  # MongoDB (might be unbounded)
        r'\.findMany\(\)',  # Prisma (unbounded)
        
        # JavaScript/TypeScript ORMs
        r'\.findAll\(\)',  # Sequelize
        r'\.find\(\)(?!\s*\.limit)',  # Mongoose without limit
        r'\.where\(\)\.fetchAll\(\)',  # Bookshelf.js
        r'Model\.find\(\)(?!.*limit)',  # Mongoose without limit
        
        # Java ORMs
        r'\.findAll\(\)',  # JPA/Hibernate
        r'\.list\(\)',  # Hibernate Criteria
        r'\.getResultList\(\)',  # JPA Query
        
        # .NET ORMs
        r'\.ToList\(\)(?!.*\.Take)',  # LINQ without Take
        r'\.ToArray\(\)(?!.*\.Take)',  # LINQ without Take
        r'context\.\w+\.ToList\(\)',  # Entity Framework
    ]
    
    # Patterns that indicate pagination (if these are missing, it's suspicious)
    PAGINATION_PATTERNS = [
        r'\.limit\s*\(',
        r'\.take\s*\(',
        r'\.skip\s*\(',
        r'\.offset\s*\(',
        r'LIMIT\s+\d+',
        r'OFFSET\s+\d+',
        r'\.page\s*\(',
        r'\.paginate\s*\(',
    ]
    
    # File extensions to check
    CODE_EXTENSIONS = ('.py', '.js', '.ts', '.java', '.cs', '.php', '.rb', '.go', '.rs')
    
    for root, dirs, files in os.walk(repo_path):
        # Skip common directories
        dirs[:] = [d for d in dirs if d not in ['.git', 'node_modules', '__pycache__', 'venv', '.venv', 'target', 'dist', 'build']]
        
        for file_name in files:
            if not file_name.endswith(CODE_EXTENSIONS):
                continue
            
            file_path = os.path.join(root, file_name)
            relative_path = os.path.relpath(file_path, repo_path)
            
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    lines = f.readlines()
                    
                for line_num, line in enumerate(lines, 1):
                    original_line = line
                    line_lower = line.lower().strip()
                    
                    # Skip comments and empty lines
                    if line_lower.startswith('#') or line_lower.startswith('//') or line_lower.startswith('*') or not line.strip():
                        continue
                    
                    # Check for SQL SELECT without WHERE or LIMIT
                    for pattern in SQL_SELECT_PATTERNS:
                        if re.search(pattern, line, re.IGNORECASE | re.MULTILINE):
                            # Extract query snippet (first 100 chars)
                            query_snippet = line.strip()[:100]
                            if len(line.strip()) > 100:
                                query_snippet += "..."
                            
                            findings.append({
                                'file_path': relative_path,
                                'line': line_num,
                                'query_snippet': query_snippet,
                                'risk_label': 'High (Full Table Scan)',
                                'type': 'SQL Query'
                            })
                            break
                    
                    # Check for ORM unbounded calls (skip if already found as SQL)
                    if not any(f['line'] == line_num and f['file_path'] == relative_path for f in findings):
                        for pattern in ORM_PATTERNS:
                            if re.search(pattern, line, re.IGNORECASE):
                                # Check if pagination is present in nearby lines (within 5 lines)
                                has_pagination = False
                                context_start = max(0, line_num - 3)
                                context_end = min(len(lines), line_num + 3)
                                context = ''.join(lines[context_start:context_end])
                                
                                for pag_pattern in PAGINATION_PATTERNS:
                                    if re.search(pag_pattern, context, re.IGNORECASE):
                                        has_pagination = True
                                        break
                                
                                if not has_pagination:
                                    query_snippet = line.strip()[:100]
                                    if len(line.strip()) > 100:
                                        query_snippet += "..."
                                    
                                    findings.append({
                                        'file_path': relative_path,
                                        'line': line_num,
                                        'query_snippet': query_snippet,
                                        'risk_label': 'High (Full Table Scan)',
                                        'type': 'ORM Call'
                                    })
                                    break
                    
                    # Check for findAll/all() without filters (more specific check)
                    # Skip if already found in previous ORM pattern check
                    if not any(f['line'] == line_num and f['file_path'] == relative_path for f in findings):
                        if re.search(r'\.(?:findAll|all)\(\)', line, re.IGNORECASE):
                            # Check if there's a filter/where before this call
                            context_start = max(0, line_num - 10)
                            context = ''.join(lines[context_start:line_num])
                            
                            has_filter = re.search(r'\.(?:filter|where|find|query)', context, re.IGNORECASE)
                            
                            if not has_filter:
                                query_snippet = line.strip()[:100]
                                if len(line.strip()) > 100:
                                    query_snippet += "..."
                                
                                findings.append({
                                    'file_path': relative_path,
                                    'line': line_num,
                                    'query_snippet': query_snippet,
                                    'risk_label': 'High (Full Table Scan)',
                                    'type': 'ORM Call (No Filter)'
                                })
                            
            except Exception as e:
                # Skip files that can't be read
                continue
    
    return findings

