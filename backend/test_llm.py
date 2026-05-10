import sys
sys.path.append('.')
from llm_service import optimize_code_with_llm

# Test with simple code
test_code = '''def add_numbers(a, b):
    return a + b'''

print('Testing LLM optimization...')
analysis = {'complexity_analysis': {'cyclomatic_complexity': 5, 'max_loop_depth': 2, 'recursive_functions': []}, 'code_smells': {'unused_imports': [], 'global_variables': [], 'long_functions': []}}

result = optimize_code_with_llm(test_code, analysis)
print('Result keys:', list(result.keys()))
print('Optimized code:', result.get('optimized_code', 'No code')[:100])
print('Original code length:', len(test_code))
print('Optimized code length:', len(result.get('optimized_code', '')))
print('Are codes different?', test_code != result.get('optimized_code', ''))
