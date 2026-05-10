import ast
from typing import Dict, List, Set, Optional


def analyze_code(code: str) -> Dict:
    """
    Perform static analysis on Python code using built-in libraries only.
    
    Args:
        code: Python source code as string
        
    Returns:
        Dict containing analysis results with structure:
        {
            "syntax_valid": bool,
            "syntax_error": str,
            "metrics": {
                "functions": int,
                "classes": int,
                "lines": int,
                "imports": int
            },
            "code_smells": {
                "long_functions": list,
                "unused_imports": list,
                "global_variables": list
            },
            "complexity_analysis": {
                "cyclomatic_complexity": int,
                "max_loop_depth": int,
                "recursive_functions": list
            }
        }
    """
    result = {
        "syntax_valid": True,
        "syntax_error": "",
        "metrics": {
            "functions": 0,
            "classes": 0,
            "lines": 0,
            "imports": 0
        },
        "code_smells": {
            "long_functions": [],
            "unused_imports": [],
            "global_variables": []
        },
        "complexity_analysis": {
            "cyclomatic_complexity": 0,
            "max_loop_depth": 0,
            "recursive_functions": []
        }
    }
    
    # 1) Syntax Check
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        result["syntax_valid"] = False
        result["syntax_error"] = f"Line {e.lineno}: {e.msg}"
        return result
    except Exception as e:
        result["syntax_valid"] = False
        result["syntax_error"] = f"Parse error: {str(e)}"
        return result
    
    # 2) Basic Metrics
    try:
        result["metrics"] = _calculate_metrics(code, tree)
    except Exception as e:
        result["metrics"] = {"functions": 0, "classes": 0, "lines": 0, "imports": 0}
        print(f"Warning: Error calculating metrics: {e}")
    
    # 3) Code Smell Checks
    try:
        result["code_smells"] = _check_code_smells(code, tree)
    except Exception as e:
        result["code_smells"] = {"long_functions": [], "unused_imports": [], "global_variables": []}
        print(f"Warning: Error checking code smells: {e}")
    
    # 4) Complexity Analysis
    try:
        result["complexity_analysis"] = _analyze_complexity(tree)
    except Exception as e:
        result["complexity_analysis"] = {"cyclomatic_complexity": 0, "max_loop_depth": 0, "recursive_functions": []}
        print(f"Warning: Error analyzing complexity: {e}")
    
    return result


def _calculate_metrics(code: str, tree: ast.AST) -> Dict[str, int]:
    """Calculate basic code metrics."""
    metrics = {
        "functions": 0,
        "classes": 0,
        "lines": 0,
        "imports": 0
    }
    
    # Count non-empty lines
    lines = code.split('\n')
    metrics["lines"] = len([line for line in lines if line.strip()])
    
    # Walk through AST to count functions, classes, and imports
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            metrics["functions"] += 1
        elif isinstance(node, ast.ClassDef):
            metrics["classes"] += 1
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            metrics["imports"] += 1
    
    return metrics


def _check_code_smells(code: str, tree: ast.AST) -> Dict[str, list]:
    """Check for simple code smells and return detailed arrays."""
    code_smells = {
        "long_functions": [],
        "unused_imports": [],
        "global_variables": []
    }
    
    # Get all imported names
    imported_names = _get_imported_names(tree)
    
    # Get all used names in the code
    used_names = _get_used_names(tree)
    
    # Check for unused imports
    unused_imports = imported_names - used_names
    code_smells["unused_imports"] = list(unused_imports)
    
    # Check for functions longer than 30 lines
    code_smells["long_functions"] = _count_long_functions(tree, 30)
    
    # Check for global variables (assignments at module level)
    try:
        code_smells["global_variables"] = _count_global_variables(tree)
    except Exception as e:
        code_smells["global_variables"] = []
        print(f"Warning: Could not parse global variables: {e}")
    
    return code_smells


def _get_imported_names(tree: ast.AST) -> Set[str]:
    """Extract all imported names from the AST."""
    imported_names = set()
    
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                # Get the name being imported (e.g., 'os' from 'import os')
                imported_names.add(alias.asname if alias.asname else alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                # Get the name being imported (e.g., 'path' from 'from os import path')
                imported_names.add(alias.asname if alias.asname else alias.name)
    
    return imported_names


def _get_used_names(tree: ast.AST) -> Set[str]:
    """Extract all used names from the AST (excluding definitions)."""
    used_names = set()
    
    for node in ast.walk(tree):
        # Name usage in expressions
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used_names.add(node.id)
        # Attribute access (e.g., os.path)
        elif isinstance(node, ast.Attribute):
            # Get the base name (e.g., 'os' from 'os.path')
            if isinstance(node.value, ast.Name):
                used_names.add(node.value.id)
    
    return used_names


def _count_long_functions(tree: ast.AST, max_lines: int) -> List[str]:
    """Get names of functions that exceed the maximum line limit."""
    long_functions = []
    
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            # Calculate function length by counting lines between first and last statement
            if hasattr(node, 'body') and node.body:
                first_line = node.body[0].lineno
                last_line = node.body[-1].end_lineno if hasattr(node.body[-1], 'end_lineno') else first_line
                function_lines = last_line - first_line + 1
                
                if function_lines > max_lines:
                    long_functions.append(node.name)
    
    return long_functions


def _count_global_variables(tree: ast.AST) -> List[str]:
    """Get names of global variables at module level."""
    global_variables = []
    
    try:
        # Find assignments at module level
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                # Check if this assignment is at module level
                is_module_level = _is_module_level_assignment(node, tree)
                
                if is_module_level:
                    # This is a module-level assignment
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            global_variables.append(target.id)
        
        # Also check for global statements
        for node in ast.walk(tree):
            if isinstance(node, ast.Global):
                for name in node.names:
                    if name not in global_variables:
                        global_variables.append(name)
                        
    except Exception as e:
        # Handle parsing errors gracefully
        print(f"Warning: Error parsing global variables: {e}")
        return []
    
    return global_variables

def _is_module_level_assignment(node, tree):
    """Check if an assignment is at module level."""
    # Simple heuristic: if no enclosing function/class, it's module level
    # Walk up from the node to find if we're inside a function/class
    for parent in ast.walk(tree):
        if isinstance(parent, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            if _node_contains_child(parent, node):
                return False
    return True

def _node_contains_child(parent, child):
    """Check if a parent node contains a specific child node."""
    for subnode in ast.iter_child_nodes(parent):
        if subnode is child:
            return True
    return False


def _analyze_complexity(tree: ast.AST) -> Dict[str, any]:
    """Analyze code complexity including cyclomatic complexity, loop depth, and recursion."""
    complexity = {
        "cyclomatic_complexity": 1,  # Base complexity
        "max_loop_depth": 0,
        "recursive_functions": []
    }
    
    # Get all function definitions for recursion detection
    functions = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            functions[node.name] = node
    
    # Calculate cyclomatic complexity and detect recursion
    for node in ast.walk(tree):
        # Cyclomatic complexity increments
        if isinstance(node, (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.With)):
            complexity["cyclomatic_complexity"] += 1
        elif isinstance(node, ast.BoolOp):  # And/Or operations
            complexity["cyclomatic_complexity"] += len(node.values) - 1
        elif isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)):
            complexity["cyclomatic_complexity"] += 1
        
        # Recursion detection
        if isinstance(node, ast.Call):
            called_function = None
            
            if isinstance(node.func, ast.Name):
                # Direct function call: func()
                called_function = node.func.id
            elif isinstance(node.func, ast.Attribute):
                # Method call: obj.func() or module.func()
                called_function = node.func.attr
            
            # Check if this call is inside a function with the same name
            if called_function:
                parent = _get_parent_function(node, tree)
                if parent and parent.name == called_function:
                    if called_function not in complexity["recursive_functions"]:
                        complexity["recursive_functions"].append(called_function)
    
    # Calculate maximum loop depth
    complexity["max_loop_depth"] = _calculate_max_loop_depth(tree)
    
    return complexity


def _get_parent_function(node: ast.AST, tree: ast.AST) -> Optional[ast.FunctionDef]:
    """Get the parent function of a given AST node."""
    # This is a simplified implementation - in practice, you'd want to build a parent map
    for func_node in ast.walk(tree):
        if isinstance(func_node, ast.FunctionDef):
            # Check if node is within this function's body
            if _node_is_within(node, func_node):
                return func_node
    return None


def _node_is_within(node: ast.AST, potential_parent: ast.AST) -> bool:
    """Check if a node is within the body of a potential parent."""
    if hasattr(potential_parent, 'body'):
        for child in potential_parent.body:
            if _contains_node(child, node):
                return True
    return False


def _contains_node(container: ast.AST, target: ast.AST) -> bool:
    """Recursively check if a container AST node contains the target node."""
    if container is target:
        return True
    
    for child in ast.iter_child_nodes(container):
        if _contains_node(child, target):
            return True
    
    return False


def _calculate_max_loop_depth(tree: ast.AST) -> int:
    """Calculate the maximum nesting depth of loops in the code."""
    max_depth = 0
    
    def visit_node(node: ast.AST, current_depth: int):
        nonlocal max_depth
        
        if isinstance(node, (ast.For, ast.While)):
            current_depth += 1
            max_depth = max(max_depth, current_depth)
        
        for child in ast.iter_child_nodes(node):
            visit_node(child, current_depth)
    
    visit_node(tree, 0)
    return max_depth
