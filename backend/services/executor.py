import subprocess
import tempfile
import os
import signal
import re
import time
import sys
import ast
import multiprocessing
from multiprocessing import Queue
from typing import List, Tuple, Dict, Optional
from models.schemas import TestCase, TestResult, ScoreBreakdown, PerformanceMetrics


def execute_in_process(user_code: str, test_input: str, safe_builtins: dict, allowed_modules: set, queue: Queue):
    """
    Top-level function for secure code execution in separate process.
    
    Args:
        user_code: User-submitted code to execute
        test_input: Input to provide to code
        safe_builtins: Dictionary of safe built-in functions
        allowed_modules: Set of allowed module names
        queue: Multiprocessing queue for results
    """
    try:
        # Capture stdout
        import io
        import sys
        import time
        from contextlib import redirect_stdout, redirect_stderr
        
        # Get initial memory usage
        initial_memory = None
        try:
            import resource
            if sys.platform != "win32":
                # Unix-like systems: ru_maxrss is in KB
                memory_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                initial_memory = memory_kb / 1024.0  # Convert to MB
            else:
                # Windows: ru_maxrss is also in KB
                memory_value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                initial_memory = memory_value / 1024.0  # Convert KB to MB
        except (ImportError, AttributeError, OSError, ValueError):
            pass
        
        # Prepare controlled input injection
        input_lines = test_input.strip().split('\n') if test_input.strip() else []
        input_index = 0
        
        def mock_input(prompt=""):
            nonlocal input_index
            if input_index < len(input_lines):
                result = input_lines[input_index]
                input_index += 1
                return result
            else:
                return ""  # Return empty string if no more input
        
        # Create controlled import function
        def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
            # Extract root module name for checking
            root = name.split('.')[0]
            
            if root in allowed_modules:
                # Import module and bind it properly
                module = __import__(name, safe_globals, safe_locals, fromlist, level)
                
                # Add module to global namespace so it's accessible
                safe_globals[root] = module
                
                # If importing specific items with from ... import, add them too
                if fromlist:
                    for item in fromlist:
                        if hasattr(module, item):
                            safe_globals[item] = getattr(module, item)
                
                return module
            else:
                raise ImportError(f"Security restriction: Module '{root}' is not allowed")
        
        # Prepare execution environment with controlled input and import
        safe_builtins_with_input = safe_builtins.copy()
        safe_builtins_with_input["input"] = mock_input
        safe_builtins_with_input["__import__"] = safe_import
        
        safe_globals = {"__builtins__": safe_builtins_with_input}
        safe_locals = {}
        
        # Prepare input (fallback for non-input() based code)
        old_stdin = sys.stdin
        sys.stdin = io.StringIO(test_input)
        
        # Capture output
        stdout_buffer = io.StringIO()
        stderr_buffer = io.StringIO()
        
        try:
            with redirect_stdout(stdout_buffer), redirect_stderr(stderr_buffer):
                exec(user_code, safe_globals, safe_locals)
            
            output = stdout_buffer.getvalue()
            error = stderr_buffer.getvalue()
            
            # Get final memory usage after execution
            final_memory = None
            try:
                import resource
                if sys.platform != "win32":
                    # Unix-like systems: ru_maxrss is in KB
                    memory_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                    final_memory = memory_kb / 1024.0  # Convert to MB
                else:
                    # Windows: ru_maxrss is also in KB
                    memory_value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                    final_memory = memory_value / 1024.0  # Convert KB to MB
            except (ImportError, AttributeError, OSError, ValueError):
                pass
            
            # Calculate memory used
            memory_used = None
            if initial_memory is not None and final_memory is not None:
                memory_diff = final_memory - initial_memory
                memory_used = max(0.0, memory_diff)  # Ensure non-negative
            
            queue.put({
                "success": True,
                "output": output,
                "error": error,
                "memory_used_mb": memory_used
            })
            
        finally:
            # Restore stdin
            sys.stdin = old_stdin
            
    except Exception as e:
        queue.put({
            "success": False,
            "error": str(e),
            "memory_used_mb": None
        })


class CodeExecutor:
    def __init__(self):
        self.timeout = 5  # seconds
        self.security_timeout = 4.15  # hard timeout for secure execution
        
        # Define restricted modules and functions
        self.blocked_modules = {
            'os', 'subprocess', 'socket', 'shutil', 'pathlib', 
            'multiprocessing', 'threading', 'signal', 'ctypes'
        }
        
        self.allowed_modules = {
            'sys', 'math', 'collections', 'heapq', 'itertools', 
            'functools', 're', 'bisect', 'statistics', 'string',
            'json', 'csv', 'datetime', 'decimal', 'fractions',
            'numbers', 'random', 'typing', 'dataclasses', 'enum',
            'resource'  # Use resource module for memory measurement
        }
        
        self.restricted_functions = {
            'eval', 'exec', 'open', 'compile', '__import__', 
            'globals', 'locals', 'vars'
        }
        
        # Define safe builtins
        self.safe_builtins = {
            "print": print,
            "len": len,
            "range": range,
            "int": int,
            "float": float,
            "str": str,
            "list": list,
            "dict": dict,
            "set": set,
            "tuple": tuple,
            "abs": abs,
            "min": min,
            "max": max,
            "sum": sum,
            "sorted": sorted,
            "reversed": reversed,
            "enumerate": enumerate,
            "zip": zip,
            "map": map,
            "filter": filter,
            "all": all,
            "any": any,
            "bool": bool,
            "chr": chr,
            "ord": ord,
            "divmod": divmod,
            "pow": pow,
            "round": round,
            "type": type,
            "id": id,
            "getattr": getattr,
            "hasattr": hasattr,
            "setattr": setattr,
            "isinstance": isinstance,
            "issubclass": issubclass,
            "__build_class__": __build_class__,  # Required for class definitions
            "Exception": Exception,
            "ValueError": ValueError,
            "TypeError": TypeError,
            "KeyError": KeyError,
            "IndexError": IndexError,
            "AttributeError": AttributeError,
            "StopIteration": StopIteration,
            "AssertionError": AssertionError,   # Required for assert statements
            "RuntimeError": RuntimeError,
            "ZeroDivisionError": ZeroDivisionError,
            "__name__": "__main__",
            "__file__": "user_code.py",
            "__package__": None,
            "__doc__": None,
        }

    def normalize_output(self, output: str) -> str:
        """
        Normalize output string for robust comparison.
        
        Performs the following transformations:
        - Strip leading and trailing whitespace
        - Replace multiple whitespace characters with single space
        - Normalize line endings
        - Remove trailing newline characters
        
        Args:
            output: Raw output string from execution
            
        Returns:
            Normalized output string for comparison
        """
        if not output:
            return ""
        
        # Strip leading and trailing whitespace
        normalized = output.strip()
        
        # Replace multiple whitespace characters (spaces, tabs, newlines) with single space
        normalized = re.sub(r'\s+', ' ', normalized)
        
        # Strip again to ensure no leading/trailing spaces
        normalized = normalized.strip()
        
        return normalized

    def compare_outputs(self, actual: str, expected: str) -> Tuple[bool, float, str]:
        """
        Compare actual and expected outputs using similarity metrics.
        
        This method handles:
        - String comparison with similarity scoring
        - Numerical tolerance for floating-point numbers
        - Semantic similarity for meaning-based comparison
        - Structured data comparison (JSON/dicts/lists)
        - Mixed type comparisons
        - No-test-case scenarios
        
        Args:
            actual: Actual output from execution
            expected: Expected output from test case
            
        Returns:
            Tuple of (passed, similarity_score, similarity_type)
        """
        from services.similarity_metrics import SimilarityMetrics
        
        # Calculate similarity using the metrics utility
        result = SimilarityMetrics.calculate_similarity(actual, expected)
        
        # Handle None similarity score (no-test-case scenario)
        if result[0] is None:
            return False, None, "no_comparison"
        
        similarity_score, similarity_type, passed = result
        return passed, similarity_score, similarity_type

    def check_code_security(self, code: str) -> Optional[str]:
        """
        Check code for security violations using AST analysis.
        
        Args:
            code: User-submitted code to analyze
            
        Returns:
            None if code is safe, error message if security violation found
        """
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            return f"Syntax Error: {str(e)}"
        
        class SecurityVisitor(ast.NodeVisitor):
            def __init__(self, blocked_modules, allowed_modules, restricted_functions):
                self.blocked_modules = blocked_modules
                self.allowed_modules = allowed_modules
                self.restricted_functions = restricted_functions
                self.violation = None
            
            def visit_Import(self, node):
                for alias in node.names:
                    module_name = alias.name.split('.')[0]  # Get top-level module
                    if module_name in self.blocked_modules:
                        self.violation = f"Security restriction: Import of restricted module '{module_name}'"
                        return
                    # Note: We don't need to explicitly check allowed_modules here
                    # since we'll only allow whitelisted modules during execution
                self.generic_visit(node)
            
            def visit_ImportFrom(self, node):
                if node.module:
                    module_name = node.module.split('.')[0]  # Get top-level module
                    if module_name in self.blocked_modules:
                        self.violation = f"Security restriction: Import from restricted module '{module_name}'"
                        return
                self.generic_visit(node)
            
            def visit_Call(self, node):
                # Check for function calls
                if isinstance(node.func, ast.Name):
                    if node.func.id in self.restricted_functions:
                        self.violation = f"Security restriction: Use of restricted function '{node.func.id}'"
                        return
                
                # Check for attribute access (e.g., os.system)
                elif isinstance(node.func, ast.Attribute):
                    if isinstance(node.func.value, ast.Name):
                        if node.func.value.id in self.blocked_modules:
                            self.violation = f"Security restriction: Use of restricted module '{node.func.value.id}'"
                            return
                
                self.generic_visit(node)
        
        visitor = SecurityVisitor(self.blocked_modules, self.allowed_modules, self.restricted_functions)
        visitor.visit(tree)
        
        return visitor.violation

    def secure_execute_code(self, code: str, test_input: str) -> Dict:
        """
        Execute user code in a secure, isolated environment with controlled input injection.
        
        Args:
            code: User-submitted code to execute
            test_input: Input to provide to the code
            
        Returns:
            Dictionary with execution result or error
        """
        # Create process and queue
        queue = Queue()
        process = multiprocessing.Process(
            target=execute_in_process,
            args=(code, test_input, self.safe_builtins, self.allowed_modules, queue)
        )
        
        try:
            # Start process
            process.start()
            
            # Wait with timeout
            process.join(timeout=self.security_timeout)
            
            # Check if process is still alive (timeout)
            if process.is_alive():
                process.terminate()
                process.join(timeout=1)  # Give 1 second to terminate gracefully
                
                if process.is_alive():
                    # Force kill if still alive
                    process.kill()
                    process.join()
                
                return {
                    "success": False,
                    "error": "Execution Timeout: Code exceeded time limit."
                }
            
            # Get result from queue
            if not queue.empty():
                result = queue.get()
                return result
            else:
                return {
                    "success": False,
                    "error": "Execution failed: No output received."
                }
                
        except Exception as e:
            # Ensure process is terminated
            if process.is_alive():
                process.terminate()
                process.join()
            
            return {
                "success": False,
                "error": f"Execution error: {str(e)}"
            }

    def format_input_for_execution(self, input_string: str) -> str:
        """
        Format input string for proper stdin simulation.
        
        Converts space-separated numeric values to multi-line format.
        Example: "3 80 90 70" -> "3\n80\n90\n70\n"
        
        Args:
            input_string: Raw input string from test case
            
        Returns:
            Formatted input string with proper newlines
        """
        if not input_string or not input_string.strip():
            return input_string
        
        # Strip existing whitespace and split by whitespace
        parts = input_string.strip().split()
        
        # Check if all parts are numeric (int or float)
        if all(re.match(r'^-?\d+\.?\d*$', part) for part in parts):
            # Convert to multi-line format with trailing newline
            return '\n'.join(parts) + '\n'
        
        # If not all numeric, return original with preserved newlines
        return input_string

    def execute_code(self, code: str, test_cases: List[TestCase]) -> Tuple[List[TestResult], float, ScoreBreakdown, PerformanceMetrics]:
        """Execute code against test cases and return results with score, breakdown, and performance metrics."""
        results = []
        passed_count = 0
        syntax_error = False
        runtime_error = False
        timeout_occurred = False
        
        # Track performance metrics
        total_execution_time = 0.0
        
        # Check if test cases are provided
        has_test_cases = len(test_cases) > 0
        
        # Create temporary file for the code
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, encoding='utf-8') as temp_file:
            temp_file.write(code)
            temp_file_path = temp_file.name
        
        try:
            # First, check for syntax errors by compiling the code
            try:
                compile(code, temp_file_path, 'exec')
            except SyntaxError:
                syntax_error = True
            
            # Run code execution - either with test cases or static execution
            if has_test_cases:
                for test_case in test_cases:
                    result, execution_time, memory_used_mb = self._run_single_test(temp_file_path, test_case)
                    results.append(result)
                    
                    # Ensure execution_time is a valid number
                    if execution_time is not None and execution_time > 0:
                        total_execution_time += execution_time
                    
                    # Track maximum memory usage across all test cases
                    if memory_used_mb is not None:
                        if 'max_memory_used_mb' not in locals():
                            max_memory_used_mb = memory_used_mb
                        else:
                            max_memory_used_mb = max(max_memory_used_mb, memory_used_mb)
                    
                    if result.passed:
                        passed_count += 1
                    elif result.actual == "TIMEOUT":
                        timeout_occurred = True
                    elif result.actual.startswith("ERROR") or result.actual.startswith("SECURITY_ERROR"):
                        runtime_error = True
            else:
                # No test cases - run static execution to measure performance
                static_test_case = TestCase(input="", expected_output="")
                result, execution_time, memory_used_mb = self._run_single_test(temp_file_path, static_test_case)
                
                # Record execution time for performance metrics
                if execution_time is not None and execution_time > 0:
                    total_execution_time = execution_time
                
                # Create empty results list (no test cases to display)
                results = []
        
        finally:
            # Clean up temporary file
            try:
                os.unlink(temp_file_path)
            except OSError:
                pass
        
        # Memory measurement - only show true values, not fake estimates
        # If we can't measure actual memory usage, show None (will display as "Not Measured")
        memory_used_mb = None
        
        # Debug: Print execution time info
        print(f"DEBUG: total_execution_time = {total_execution_time}")
        print(f"DEBUG: memory_used_mb = {memory_used_mb} (true measurement only)")
        
        # Create performance metrics
        performance_metrics = PerformanceMetrics(
            execution_time_sec=round(total_execution_time, 6) if total_execution_time > 0 else None,
            memory_used_mb=memory_used_mb
        )
        
        # Calculate weighted score breakdown with dynamic weights
        score_breakdown = self._calculate_score_breakdown(
            test_cases, results, syntax_error, runtime_error, timeout_occurred, performance_metrics, has_test_cases
        )
        
        # Calculate raw score (sum of all components)
        raw_score = 0.0
        if score_breakdown.test_cases is not None:
            raw_score += score_breakdown.test_cases
        raw_score += score_breakdown.syntax
        raw_score += score_breakdown.runtime_stability
        if score_breakdown.logical_robustness is not None:
            raw_score += score_breakdown.logical_robustness
        raw_score += score_breakdown.performance
        raw_score += score_breakdown.complexity
        
        return results, raw_score, score_breakdown, performance_metrics

    def _get_memory_usage(self) -> Optional[float]:
        """Get current memory usage in MB using psutil."""
        try:
            import psutil
            # Get current process memory usage
            process = psutil.Process()
            memory_info = process.memory_info()
            memory_mb = memory_info.rss / (1024 * 1024)  # Convert bytes to MB
            return memory_mb
        except ImportError:
            # psutil not available, fallback to resource module
            try:
                import resource
                if sys.platform != "win32":
                    # Unix-like systems: ru_maxrss is in KB
                    memory_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
                    return memory_kb / 1024.0  # Convert to MB
                else:
                    # Windows: ru_maxrss is also in KB
                    memory_value = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
                    return memory_value / 1024.0  # Convert KB to MB
            except (ImportError, AttributeError, OSError, ValueError):
                return None
        except (OSError, psutil.NoSuchProcess, psutil.AccessDenied):
            return None

    def _calculate_score_breakdown(self, test_cases: List[TestCase], test_results: List[TestResult], 
                                 syntax_error: bool, runtime_error: bool, timeout_occurred: bool, 
                                 performance_metrics: PerformanceMetrics, has_test_cases: bool) -> ScoreBreakdown:
        """Calculate the weighted score breakdown with dynamic weights."""
        total_tests = len(test_cases)
        
        # Calculate passed_count from test_results
        passed_count = sum(1 for result in test_results if result.passed)
        
        # Scoring weight configuration
        weights = {
            'test_cases': 2.0,
            'syntax': 1.0,
            'runtime_stability': 1.0,
            'logical_robustness': 1.0,
            'performance': 1.0,
            'complexity': 1.0
        }
        
        # 1) Test Case Validation (2 points) - only if test cases exist
        test_cases_score = None
        if has_test_cases and total_tests > 0:
            # Calculate similarity-based score
            similarity_scores = [result.similarity_score or 0.0 for result in test_results]
            avg_similarity = sum(similarity_scores) / len(similarity_scores) if similarity_scores else 0.0
            
            # Convert similarity to points with partial credit
            if avg_similarity >= 0.95:  # Excellent match
                test_cases_score = weights['test_cases']
            elif avg_similarity >= 0.8:  # Good match
                test_cases_score = weights['test_cases'] * 0.8
            elif avg_similarity >= 0.6:  # Fair match
                test_cases_score = weights['test_cases'] * 0.6
            elif avg_similarity >= 0.4:  # Poor match
                test_cases_score = weights['test_cases'] * 0.4
            else:  # Very poor match
                test_cases_score = weights['test_cases'] * 0.2
        
        # 2) Syntax Check (1 point) - always included
        syntax_score = 0.0 if syntax_error else weights['syntax']
        
        # 3) Runtime Stability (1 point) - different logic for test cases vs static execution
        runtime_stability_score = None
        if has_test_cases:
            runtime_stability_score = 0.0 if (runtime_error or timeout_occurred) else weights['runtime_stability']
        else:
            # For static execution, base on syntax and execution completion
            runtime_stability_score = 0.0 if syntax_error or runtime_error else weights['runtime_stability'] * 0.8
        
        # 4) Logical Robustness (1 point) - different logic for test cases vs static execution
        logical_robustness_score = None
        if has_test_cases and total_tests > 0:
            logical_robustness_score = weights['logical_robustness'] if (passed_count == total_tests) else 0.0
        elif not has_test_cases and not syntax_error:
            # For static execution, give partial credit based on syntax validity
            logical_robustness_score = weights['logical_robustness'] * 0.6
        
        # 5) Performance Score (1 point) - always included
        performance_score = 0.0
        if performance_metrics.execution_time_sec is not None and performance_metrics.execution_time_sec < 1.85:
            performance_score += weights['performance'] * 0.5
        if performance_metrics.memory_used_mb is not None and performance_metrics.memory_used_mb < 50:
            performance_score += weights['performance'] * 0.5
        
        # 6) Complexity Score (1 point) - always included
        complexity_score = 0.0
        # Note: complexity_analysis will be available through the static_analysis in main.py
        
        return ScoreBreakdown(
            test_cases=test_cases_score,
            syntax=syntax_score,
            runtime_stability=runtime_stability_score,
            logical_robustness=logical_robustness_score,
            performance=performance_score,
            complexity=complexity_score
        )

    def _run_single_test(self, file_path: str, test_case: TestCase) -> Tuple[TestResult, float]:
        """Run a single test case against the code using secure execution."""
        try:
            # Debug log to verify input structure
            print("DEBUG INPUT RECEIVED:", repr(test_case.input))
            
            # Read the user code from file
            with open(file_path, 'r') as f:
                user_code = f.read()
            
            # Security check first
            security_violation = self.check_code_security(user_code)
            if security_violation:
                test_result = TestResult(
                    input=test_case.input,
                    expected=test_case.expected_output.strip(),
                    actual=f"SECURITY_ERROR: {security_violation}",
                    passed=False
                )
                return test_result, 0.0, None
            
            # Measure execution time
            start_time = time.perf_counter()
            
            # Get initial memory before execution
            initial_memory = self._get_memory_usage()
            
            # Execute code securely
            execution_result = self.secure_execute_code(user_code, test_case.input)
            
            end_time = time.perf_counter()
            execution_time = end_time - start_time
            
            # Get final memory after execution
            final_memory = self._get_memory_usage()
            
            # Calculate memory used (difference, but ensure non-negative)
            memory_used = None
            if initial_memory is not None and final_memory is not None:
                memory_diff = final_memory - initial_memory
                memory_used = max(0.0, memory_diff)  # Ensure non-negative
            
            if execution_result["success"]:
                stdout = execution_result["output"]
                stderr = execution_result.get("error", "")
                memory_used_mb = execution_result.get("memory_used_mb")
                
                # Compare outputs with similarity metrics
                passed, similarity_score, similarity_type = self.compare_outputs(stdout, test_case.expected_output)
                
                test_result = TestResult(
                    input=test_case.input,
                    expected=test_case.expected_output.strip(),  # Keep original for display
                    actual=stdout.strip(),  # Keep original for display
                    passed=passed,
                    similarity_score=similarity_score,
                    similarity_type=similarity_type
                )
                
                return test_result, execution_time, memory_used_mb
            else:
                # Execution failed (security error, timeout, or other error)
                error_message = execution_result["error"]
                test_result = TestResult(
                    input=test_case.input,
                    expected=test_case.expected_output.strip(),
                    actual=f"ERROR: {error_message}",
                    passed=False
                )
                
                # Return appropriate execution time based on error type
                if "timeout" in error_message.lower():
                    return test_result, self.security_timeout, None
                else:
                    return test_result, 0.0, None
            
        except Exception as e:
            # Handle any other execution errors
            test_result = TestResult(
                input=test_case.input,
                expected=test_case.expected_output.strip(),
                actual=f"ERROR: {str(e)}",
                passed=False
            )
            
            return test_result, 0.0, None  # Return 0 for failed executions
