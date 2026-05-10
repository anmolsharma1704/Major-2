import sys
sys.path.append('.')
from llm_service import optimize_code_with_llm

# Test with a simple code that should be optimized
test_code = '''def add_numbers(a, b):
    # This is inefficient - should be optimized
    result = 0
    for i in range(a):
        result += i
    return result + b'''

print('Testing LLM optimization with code that should be optimized...')
analysis = {'complexity_analysis': {'cyclomatic_complexity': 10, 'max_loop_depth': 2, 'recursive_functions': []}, 'code_smells': {'unused_imports': [], 'global_variables': [], 'long_functions': []}}

result = optimize_code_with_llm(test_code, analysis)
print('Result type:', type(result))
print('Has error key:', 'error' in result)
if 'error' in result:
    print('Error:', result['error'])
else:
    original = test_code.strip()
    optimized = result.get('optimized_code', '').strip()
    print('Original length:', len(original))
    print('Optimized length:', len(optimized))
    print('Codes are different:', original != optimized)
    print('Original:', repr(original))
    print('Optimized:', repr(optimized))
