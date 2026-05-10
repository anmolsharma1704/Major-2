from pydantic import BaseModel
from typing import List, Optional


class PerformanceMetrics(BaseModel):
    execution_time_sec: Optional[float] = None
    memory_used_mb: Optional[float] = None


class ComplexityAnalysis(BaseModel):
    cyclomatic_complexity: int
    max_loop_depth: int
    recursive_functions: List[str]


class StaticAnalysisResult(BaseModel):
    syntax_valid: bool
    syntax_error: str
    metrics: dict
    code_smells: dict
    complexity_analysis: Optional[ComplexityAnalysis] = None


class TestCase(BaseModel):
    input: str
    expected_output: str


class SubmissionRequest(BaseModel):
    language: str
    code: str
    test_cases: List[TestCase]


class CodeRequest(BaseModel):
    language: str
    code: str


class OptimizationResponse(BaseModel):
    optimized_code: str
    explanation: str
    improvements: List[str]


class TestResult(BaseModel):
    input: str
    expected: str
    actual: str
    passed: bool
    similarity_score: Optional[float] = None  # 0.0 to 1.0
    similarity_type: Optional[str] = None     # "exact", "numerical", "string", "semantic"


class ExecutionResults(BaseModel):
    total: int
    passed: int
    failed: int
    details: List[TestResult]


class ScoreBreakdown(BaseModel):
    test_cases: Optional[float] = None
    syntax: float
    runtime_stability: float
    logical_robustness: Optional[float] = None
    performance: float
    complexity: float


class SubmissionResponse(BaseModel):
    static_analysis: StaticAnalysisResult
    execution_results: ExecutionResults
    performance_metrics: PerformanceMetrics
    score: float
    score_breakdown: ScoreBreakdown
    score_max: float = 5.0
    raw_score: float
    raw_max: float
    test_case_mode: bool
