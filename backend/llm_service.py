import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

try:
    import ollama
except ImportError:
    ollama = None


def _load_env_file() -> None:
    env_paths = [
        os.path.join(os.getcwd(), ".env"),
        os.path.join(os.path.dirname(__file__), ".env"),
    ]

    for env_path in env_paths:
        if not os.path.exists(env_path):
            continue
        with open(env_path, "r", encoding="utf-8") as env_file:
            for line in env_file:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()


GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
PHI3_MODEL = os.getenv("PHI3_MODEL", "phi3:mini")
LLM_TIMEOUT_SECONDS = int(os.getenv("LLM_TIMEOUT_SECONDS", "45"))


class LLMProviderError(Exception):
    """Raised when an LLM provider cannot return a usable optimization."""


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
    complexity = analysis.get('complexity_analysis') or {}
    cyclomatic = complexity.get('cyclomatic_complexity', 'Unknown')
    max_loop_depth = complexity.get('max_loop_depth', 'Unknown')
    
    code_smells = analysis.get('code_smells') or {}
    global_variables = code_smells.get('global_variables', [])
    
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


def _configured_gemini_model() -> str:
    model = os.getenv("GEMINI_MODEL", GEMINI_MODEL).strip()
    if model.startswith("models/"):
        model = model.split("/", 1)[1]
    return model


def _configured_phi3_model() -> str:
    return os.getenv("PHI3_MODEL", PHI3_MODEL).strip()


def _extract_gemini_text(payload: dict) -> str:
    candidates = payload.get("candidates") or []
    if not candidates:
        raise LLMProviderError("Gemini returned no candidates")

    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    text_parts = [part.get("text", "") for part in parts if part.get("text")]
    llm_response = "".join(text_parts).strip()
    if not llm_response:
        raise LLMProviderError("Gemini returned an empty response")
    return llm_response


def _call_gemini(prompt: str) -> str:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise LLMProviderError("GEMINI_API_KEY is not set")

    model = _configured_gemini_model()
    url = GEMINI_API_URL.format(model=urllib.parse.quote(model, safe=""))
    body = {
        "systemInstruction": {
            "parts": [
                {"text": "You are a strict JSON generator. Return only valid JSON."}
            ]
        },
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 2000,
            "responseMimeType": "application/json"
        }
    }

    print(f"DEBUG: Calling Gemini with model {model}")
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=LLM_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="ignore")
        raise LLMProviderError(f"Gemini API error {e.code}: {error_body[:300]}") from e
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise LLMProviderError(f"Gemini request failed: {e}") from e

    return _extract_gemini_text(payload)


def _call_phi3(prompt: str) -> str:
    if ollama is None:
        raise LLMProviderError("Ollama Python package is not installed")

    model = _configured_phi3_model()
    print(f"DEBUG: Calling Ollama fallback with model {model}")
    response = ollama.chat(
        model=model,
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
    return response['message']['content'].strip()


def _strip_json_fences(llm_response: str) -> str:
    llm_response = llm_response.strip()
    if llm_response.startswith('```json'):
        llm_response = llm_response[7:]
    elif llm_response.startswith('```'):
        llm_response = llm_response[3:]
    if llm_response.endswith('```'):
        llm_response = llm_response[:-3]
    return llm_response.strip()


def _parse_and_validate_response(llm_response: str, user_code: str, provider_name: str) -> dict:
    import ast

    print(f"DEBUG: {provider_name} response length: {len(llm_response)} characters")
    print(f"DEBUG: {provider_name} raw response: {llm_response[:200]}...")

    try:
        optimized_data = json.loads(_strip_json_fences(llm_response))
    except json.JSONDecodeError as e:
        raise LLMProviderError(f"{provider_name} returned invalid JSON") from e

    required_fields = ['optimized_code', 'explanation', 'improvements']
    for field in required_fields:
        if field not in optimized_data:
            raise LLMProviderError(f"{provider_name} response missing required field: {field}")

    code_to_test = optimized_data.get('optimized_code', "")
    print(f"DEBUG: Validating {provider_name} code (first 200 chars): {code_to_test[:200]}")
    print(f"DEBUG: {provider_name} code length: {len(code_to_test)}")

    if 'def __init__ """' in code_to_test or 'def __init__\n"""' in code_to_test:
        raise LLMProviderError(f"{provider_name} generated a docstring in a function header")

    # This catches patterns like: def __init__\n    """docstring"""(self):
    pattern = r'def\s+__init__[\s\S]*?"""[\s\S]*?\)'
    regex_match = re.search(pattern, code_to_test)
    print(f"DEBUG: {provider_name} regex match result: {regex_match is not None}")
    if regex_match:
        print(f"DEBUG: Matched text: {regex_match.group()[:100]}")
        raise LLMProviderError(f"{provider_name} generated a docstring before parameters")

    try:
        if not code_to_test:
            raise ValueError("Empty code generated")
        print(f"DEBUG: Attempting AST parse for {provider_name} code...")
        ast.parse(code_to_test)
        print("DEBUG: AST parse successful - code is valid")
    except (SyntaxError, ValueError) as e:
        raise LLMProviderError(f"{provider_name} generated invalid Python: {e}") from e

    improvements = optimized_data.get('improvements')
    if isinstance(improvements, str):
        optimized_data['improvements'] = [improvements]
    elif not isinstance(improvements, list):
        optimized_data['improvements'] = []

    optimized_data['optimized_code'] = str(optimized_data.get('optimized_code', ""))
    optimized_data['explanation'] = str(optimized_data.get('explanation', ""))

    if optimized_data['optimized_code'] == user_code:
        optimized_data['improvements'].append("No major optimization possible or model limitation.")

    return optimized_data


def optimize_code_with_llm(user_code: str, analysis: dict) -> dict:
    """
    Optimize user code using Gemini first, then Phi3 through Ollama as fallback.

    Args:
        user_code: The user's original code
        analysis: Static analysis results

    Returns:
        Dictionary with optimized code and improvements
    """
    prompt = build_prompt(user_code, analysis)
    print(f"DEBUG: User code length: {len(user_code)} characters")

    failures = []
    providers = [
        ("Gemini", _call_gemini),
        ("Phi3", _call_phi3),
    ]

    for provider_name, provider_call in providers:
        try:
            llm_response = provider_call(prompt)
            return _parse_and_validate_response(llm_response, user_code, provider_name)
        except Exception as e:
            message = f"{provider_name} failed: {str(e)}"
            print(f"DEBUG: {message}")
            failures.append(message)

    return {
        'optimized_code': user_code,
        'explanation': 'AI optimization failed for Gemini and Phi3. Original code preserved.',
        'improvements': failures + ['Original code preserved']
    }
