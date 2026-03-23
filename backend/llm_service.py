import ollama
import json
from typing import Dict, Any


def build_prompt(user_code: str, analysis: dict) -> str:
    """
    Build an aggressive optimization prompt for the LLM.
    
    Args:
        user_code: The user's original code
        analysis: Static analysis results
        
    Returns:
        Prompt string for the LLM
    """
    # Extract relevant metrics from analysis
    complexity = analysis.get('complexity_analysis', {})
    cyclomatic = complexity.get('cyclomatic_complexity', 'Unknown')
    max_loop_depth = complexity.get('max_loop_depth', 'Unknown')
    recursive_functions = complexity.get('recursive_functions', [])
    
    code_smells = analysis.get('code_smells', {})
    unused_imports = code_smells.get('unused_imports', [])
    global_variables = code_smells.get('global_variables', [])
    long_functions = code_smells.get('long_functions', [])
    
    prompt = f"""YOU ARE AN AGGRESSIVE CODE OPTIMIZER. YOUR JOB IS TO DRAMATICALLY IMPROVE ALGORITHMIC EFFICIENCY.

ORIGINAL CODE:
```python
{user_code}
```

STATIC ANALYSIS METRICS:
- Cyclomatic Complexity: {cyclomatic}
- Maximum Loop Depth: {max_loop_depth}
- Recursive Functions: {', '.join(recursive_functions) if recursive_functions else 'None'}
- Unused Imports: {', '.join(unused_imports) if unused_imports else 'None'}
- Global Variables: {', '.join(global_variables) if global_variables else 'None'}
- Long Functions: {', '.join(long_functions) if long_functions else 'None'}

CRITICAL OPTIMIZATION REQUIREMENTS:

1. DETECT AND ELIMINATE O(n²) NESTED LOOPS:
   - Find nested loops that iterate over the same collection
   - Replace with hash-based approaches using sets or dictionaries
   - Convert nested searches to direct lookups (O(1) instead of O(n²))
   - Use collections.Counter for frequency counting
   - Use set operations for membership testing

2. REDUCE ALGORITHMIC COMPLEXITY:
   - If you see nested loops, you MUST optimize them
   - Look for repeated calculations - cache results
   - Eliminate redundant iterations
   - Use built-in functions (sum, max, min, any, all) instead of manual loops
   - Apply list comprehensions where appropriate

3. REMOVE CODE SMELLS:
   - Delete ALL unused imports: {', '.join(unused_imports) if unused_imports else 'None'}
   - Eliminate global variables: {', '.join(global_variables) if global_variables else 'None'}
   - Break down long functions into smaller functions
   - Add early returns to reduce nesting

4. IMPROVE READABILITY:
   - Simplify nested conditionals
   - Use early returns instead of deep nesting
   - Add meaningful variable names
   - Include type hints and docstrings

WARNING: DO NOT SIMPLY REFORMAT CODE!
- If the code has nested loops, you MUST optimize them
- Do NOT return identical logic if optimization is possible
- Actually improve algorithmic efficiency, not just formatting
- If no optimization is possible, explain why in the explanation

OPTIMIZATION STRATEGIES TO CONSIDER:
- Replace nested loops with set/dict lookups
- Use collections.defaultdict for grouping
- Apply memoization for repeated calculations
- Use itertools for efficient iteration
- Implement early termination conditions
- Cache expensive computations

RETURN ONLY VALID JSON:
{{
    "optimized_code": "...",
    "explanation": "...",
    "improvements": ["...", "..."]
}}

EXPLANATION SHOULD INCLUDE:
- What inefficiencies you found
- How you optimized them
- Performance improvements achieved

IMPROVEMENTS SHOULD LIST:
- Specific optimizations made
- Complexity improvements
- Code quality enhancements

REMEMBER: NO MARKDOWN, NO EXPLANATIONS OUTSIDE JSON, ONLY VALID JSON!"""
    
    return prompt


def optimize_code_with_llm(user_code: str, analysis: dict) -> dict:
    """
    Optimize user code using local Ollama LLM.
    
    Args:
        user_code: The user's original code
        analysis: Static analysis results
        
    Returns:
        Dictionary with optimized code and improvements
    """
    try:
        # Build the prompt
        prompt = build_prompt(user_code, analysis)
        
        # Call Ollama API
        response = ollama.chat(
            model='phi3:mini',
            messages=[
                {
                    'role': 'system',
                    'content': 'You are a strict JSON generator. Return only valid JSON.'
                },
                {
                    'role': 'user', 
                    'content': prompt
                }
            ],
            options={
                'temperature': 0.2,
                'num_predict': 2000
            }
        )
        
        # Extract and parse the response
        llm_response = response['message']['content'].strip()
        
        # Try to parse as JSON
        try:
            # Remove any potential markdown code blocks
            if llm_response.startswith('```json'):
                llm_response = llm_response[7:]
            if llm_response.endswith('```'):
                llm_response = llm_response[:-3]
            llm_response = llm_response.strip()
            
            optimized_data = json.loads(llm_response)
            
            # Validate required fields
            required_fields = ['optimized_code', 'explanation', 'improvements']
            for field in required_fields:
                if field not in optimized_data:
                    raise ValueError(f"Missing required field: {field}")
            
            return optimized_data
            
        except (json.JSONDecodeError, ValueError) as e:
            # Return fallback if JSON parsing fails
            return {
                'optimized_code': user_code,
                'explanation': f'Model returned invalid JSON: {str(e)}',
                'improvements': ['JSON parsing failed', 'Original code preserved']
            }
            
    except Exception as e:
        # Handle Ollama service errors
        if 'connection' in str(e).lower() or 'refused' in str(e).lower():
            return {
                'error': 'Ollama service not available'
            }
        
        # Return fallback for other errors
        return {
            'optimized_code': user_code,
            'explanation': f'LLM optimization failed: {str(e)}',
            'improvements': ['Optimization failed', 'Original code preserved']
        }
