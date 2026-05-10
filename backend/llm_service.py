import ollama
import json
import re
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
    
    prompt = f"""You are a senior Python performance engineer.

TASK: Optimize the Python code below. 
IMPORTANT: Return ONLY a JSON object. No extra talking.

ORIGINAL CODE:
{user_code}

STATIC ANALYSIS:
- Complexity: {cyclomatic}
- Loops: {max_loop_depth}
- Global Vars: {', '.join(global_variables) if global_variables else 'None'}

RULES:
1. Provide optimized code in the "optimized_code" field.
2. The code must be VALID Python.
3. DO NOT use docstrings (strings inside triple quotes) inside function headers.
4. If you see a nested loop, try to use a dictionary or set to make it O(n).
5. Remove any unused logic.

JSON FORMAT:
{{
    "optimized_code": "...",
    "explanation": "...",
    "improvements": ["list", "of", "changes"]
}}"""
    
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
        
        print(f"DEBUG: Calling Ollama with model phi3:mini")
        print(f"DEBUG: User code length: {len(user_code)} characters")
        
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
        
        # Extract and parse response
        llm_response = response['message']['content'].strip()
        print(f"DEBUG: Ollama response length: {len(llm_response)} characters")
        print(f"DEBUG: Ollama raw response: {llm_response[:200]}...")
        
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
            
            # --- SYNTAX VALIDATION ---
            import ast
            code_to_test = optimized_data.get('optimized_code', "")
            
            # Debug: Print the code being tested (first 200 chars)
            print(f"DEBUG: Validating code (first 200 chars): {code_to_test[:200]}")
            print(f"DEBUG: Code length: {len(code_to_test)}")
            
            # Direct pattern check for the common AI error
            if 'def __init__ """' in code_to_test or 'def __init__\n"""' in code_to_test:
                print("DEBUG: LLM produced the common docstring error. Falling back.")
                return {
                    'optimized_code': user_code,
                    'explanation': 'The AI generated code with a syntax error (docstring in function header). Reverting to original to protect your score.',
                    'improvements': ['Syntax validation failed - keeping original code']
                }
            
            # Regex pattern to catch docstring between def __init__ and closing parenthesis
            # This catches patterns like: def __init__\n    """docstring"""(self):
            pattern = r'def\s+__init__[\s\S]*?"""[\s\S]*?\)'
            regex_match = re.search(pattern, code_to_test)
            print(f"DEBUG: Regex match result: {regex_match is not None}")
            if regex_match:
                print(f"DEBUG: Matched text: {regex_match.group()[:100]}")
            if regex_match:
                print("DEBUG: LLM produced docstring between function name and parameters. Falling back.")
                return {
                    'optimized_code': user_code,
                    'explanation': 'The AI generated code with a syntax error (docstring in function header). Reverting to original to protect your score.',
                    'improvements': ['Syntax validation failed - keeping original code']
                }
            
            try:
                if not code_to_test:
                    raise ValueError("Empty code generated")
                print("DEBUG: Attempting AST parse...")
                ast.parse(code_to_test)
                print("DEBUG: AST parse successful - code is valid")
            except (SyntaxError, ValueError, Exception) as e:
                print(f"DEBUG: LLM produced invalid Python or empty code ({type(e).__name__}). Error: {str(e)[:100]}")
                return {
                    'optimized_code': user_code,
                    'explanation': 'The AI generated code with structural errors. Reverting to original to protect your score.',
                    'improvements': ['Syntax validation failed - keeping original code']
                }
            
            # Detect no-change optimization
            if optimized_data['optimized_code'] == user_code:
                # Append improvement note for no-change
                optimized_data['improvements'].append("No major optimization possible or model limitation.")
            
            return optimized_data
            
        except (json.JSONDecodeError, ValueError) as e:
            # Return fallback if JSON parsing fails
            return {
                'optimized_code': user_code,
                'explanation': 'Model failed to produce valid structured response.',
                'improvements': ['Parsing failed']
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
