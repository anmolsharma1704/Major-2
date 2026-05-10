from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from models.schemas import SubmissionRequest, SubmissionResponse, ExecutionResults, StaticAnalysisResult, PerformanceMetrics, CodeRequest, OptimizationResponse
from services.executor import CodeExecutor
from services.static_analyzer import analyze_code
from llm_service import optimize_code_with_llm

app = FastAPI(title="CodeSense API", version="1.0.0")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify actual origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize executor
executor = CodeExecutor()


@app.post("/submit", response_model=SubmissionResponse)
async def submit_code(submission: SubmissionRequest):
    """Submit code for evaluation."""
    
    # Validate language (currently only Python supported)
    if submission.language.lower() != "python":
        raise HTTPException(status_code=400, detail="Only Python is currently supported")
    
    try:
        # Perform static analysis first
        static_analysis = StaticAnalysisResult(**analyze_code(submission.code))
        
        # If syntax is invalid, skip execution and return early with score 0
        if not static_analysis.syntax_valid:
            empty_execution_results = ExecutionResults(
                total=0,
                passed=0,
                failed=0,
                details=[]
            )
            
            from models.schemas import ScoreBreakdown, PerformanceMetrics
            empty_score_breakdown = ScoreBreakdown(
                test_cases=0.0,
                syntax=0.0,
                runtime_stability=0.0,
                logical_robustness=0.0,
                performance=0.0,
                complexity=0.0
            )
            
            empty_performance_metrics = PerformanceMetrics(
                execution_time_sec=0.0,
                memory_used_mb=None
            )
            
            return SubmissionResponse(
                static_analysis=static_analysis,
                execution_results=empty_execution_results,
                performance_metrics=empty_performance_metrics,
                score=0.0,
                score_breakdown=empty_score_breakdown,
                score_max=5.0,
                raw_score=0.0,
                raw_max=0.0,
                test_case_mode=(len(submission.test_cases) > 0)
            )
        
        # Detect mode
        has_test_cases = len(submission.test_cases) > 0
        
        if has_test_cases:
            # TEST CASE MODE
            test_results, raw_score, score_breakdown, performance_metrics = executor.execute_code(
                submission.code, submission.test_cases
            )
        else:
            # STATIC MODE (NO TEST CASES)
            test_results = []
            
            from models.schemas import ScoreBreakdown, PerformanceMetrics
            
            score_breakdown = ScoreBreakdown(
                test_cases=None,
                syntax=1.0 if static_analysis.syntax_valid else 0.0,
                runtime_stability=1.0,
                logical_robustness=None,
                performance=0.5,
                complexity=0.0  # will be updated later
            )
            
            performance_metrics = PerformanceMetrics(
                execution_time_sec=None,
                memory_used_mb=None
            )
            
            raw_score = (
                score_breakdown.syntax +
                score_breakdown.runtime_stability +
                score_breakdown.performance
            )
        
        # Calculate complexity score based on static analysis
        if static_analysis.syntax_valid and static_analysis.complexity_analysis:
            cyclomatic_complexity = static_analysis.complexity_analysis.cyclomatic_complexity
            
            # Gradual complexity scoring
            if cyclomatic_complexity <= 8:
                complexity_score = 1.0
            elif 9 <= cyclomatic_complexity <= 12:
                complexity_score = 0.7
            elif 13 <= cyclomatic_complexity <= 16:
                complexity_score = 0.4
            else:  # > 16
                complexity_score = 0.0
        else:
            complexity_score = 0.0
        
        # Update the score breakdown with complexity score
        score_breakdown.complexity = complexity_score
        
        # Update raw_score in static mode after complexity calculation
        if not has_test_cases:
            raw_score += score_breakdown.complexity
        else:
            # Recalculate raw score with complexity included (test case mode)
            raw_score = 0.0
            if score_breakdown.test_cases is not None:
                raw_score += score_breakdown.test_cases
            raw_score += score_breakdown.syntax
            raw_score += score_breakdown.runtime_stability
            if score_breakdown.logical_robustness is not None:
                raw_score += score_breakdown.logical_robustness
            raw_score += score_breakdown.performance
            raw_score += score_breakdown.complexity
        
        # Calculate maximum possible score dynamically
        has_test_cases = len(submission.test_cases) > 0
        test_case_mode = has_test_cases
        max_possible_score = 0.0
        
        if test_case_mode:
            max_possible_score += 2.0  # test_cases
            max_possible_score += 1.0  # logical_robustness
            max_possible_score += 1.0  # runtime_stability
        max_possible_score += 1.0  # syntax
        max_possible_score += 1.0  # performance
        max_possible_score += 1.0  # complexity
        
        # Normalize final score to 5-point scale
        if max_possible_score == 0:
            normalized_score = 0
        else:
            normalized_score = (raw_score / max_possible_score) * 5
        normalized_score = round(normalized_score, 2)
        
        # Ensure exact 5.0 when raw_score equals max_possible_score (handles floating point precision)
        if abs(raw_score - max_possible_score) < 0.0001:
            normalized_score = 5.0
        
        # Calculate statistics
        total_tests = len(test_results)
        passed_tests = sum(1 for result in test_results if result.passed)
        failed_tests = total_tests - passed_tests
        
        # Create execution results
        execution_results = ExecutionResults(
            total=total_tests,
            passed=passed_tests,
            failed=failed_tests,
            details=test_results
        )
        
        # Return response with static analysis, performance metrics, and score breakdown
        return SubmissionResponse(
            static_analysis=static_analysis,
            execution_results=execution_results,
            performance_metrics=performance_metrics,
            score=normalized_score,
            score_breakdown=score_breakdown,
            score_max=5.0,
            raw_score=raw_score,
            raw_max=max_possible_score,
            test_case_mode=has_test_cases
        )
        
    except Exception as e:
        import traceback
        print("===== BACKEND ERROR =====")
        traceback.print_exc()
        print("Error:", str(e))
        print("=========================")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/optimize", response_model=OptimizationResponse)
async def optimize_code(request: CodeRequest):
    """Optimize code using Gemini first, with Phi3 as a fallback."""
    
    # Validate language (currently only Python supported)
    if request.language.lower() != "python":
        raise HTTPException(status_code=400, detail="Only Python is currently supported")
    
    try:
        # Run static analysis first
        static_analysis = StaticAnalysisResult(**analyze_code(request.code))
        
        # Convert static analysis to dict for LLM service
        analysis_dict = {
            'syntax_valid': static_analysis.syntax_valid,
            'syntax_error': static_analysis.syntax_error,
            'metrics': static_analysis.metrics,
            'code_smells': static_analysis.code_smells,
            'complexity_analysis': static_analysis.complexity_analysis.model_dump() if static_analysis.complexity_analysis else None
        }
        
        # Optimize code with LLM
        optimization_result = optimize_code_with_llm(request.code, analysis_dict)
        
        # Check for LLM service error
        if 'error' in optimization_result:
            raise HTTPException(status_code=503, detail=optimization_result['error'])
        
        return OptimizationResponse(
            optimized_code=optimization_result['optimized_code'],
            explanation=optimization_result['explanation'],
            improvements=optimization_result['improvements']
        )
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print("===== OPTIMIZATION ERROR =====")
        traceback.print_exc()
        print("Error:", str(e))
        print("==============================")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/")
async def root():
    """Root endpoint to check API status."""
    return {"message": "CodeSense API is running"}


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
