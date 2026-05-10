"""
Similarity metrics for comparing actual and expected outputs.
Provides multiple algorithms for different data types.
"""

import math
import re
from typing import Tuple, Optional, Any, Union
from difflib import SequenceMatcher


class SimilarityMetrics:
    """Utility class for calculating similarity between outputs."""
    
    @staticmethod
    def numerical_similarity(actual: str, expected: str, tolerance: float = 1e-6) -> Tuple[float, str]:
        """
        Calculate similarity between numerical values.
        
        Args:
            actual: Actual output string
            expected: Expected output string  
            tolerance: Numerical tolerance for comparison
            
        Returns:
            Tuple of (similarity_score, similarity_type)
        """
        try:
            # Parse both as numbers
            actual_num = float(actual.strip())
            expected_num = float(expected.strip())
            
            # Use math.isclose for numerical comparison
            if math.isclose(actual_num, expected_num, rel_tol=tolerance, abs_tol=tolerance):
                return 1.0, "numerical"
            else:
                # Calculate relative difference for partial credit
                if expected_num == 0:
                    # Avoid division by zero
                    diff = abs(actual_num - expected_num)
                    similarity = max(0.0, 1.0 - diff)
                else:
                    relative_diff = abs(actual_num - expected_num) / abs(expected_num)
                    similarity = max(0.0, 1.0 - relative_diff)
                
                return similarity, "numerical"
                
        except (ValueError, TypeError):
            return 0.0, "numerical"
    
    @staticmethod
    def string_similarity(actual: str, expected: str) -> Tuple[float, str]:
        """
        Calculate string similarity using Levenshtein distance.
        
        Args:
            actual: Actual output string
            expected: Expected output string
            
        Returns:
            Tuple of (similarity_score, similarity_type)
        """
        # Normalize both strings
        actual_norm = actual.strip().lower()
        expected_norm = expected.strip().lower()
        
        if actual_norm == expected_norm:
            return 1.0, "exact"
        
        # Use SequenceMatcher for similarity calculation
        matcher = SequenceMatcher(None, actual_norm, expected_norm)
        similarity = matcher.ratio()
        
        return similarity, "string"
    
    @staticmethod
    def semantic_similarity(actual: str, expected: str) -> Tuple[float, str]:
        """
        Calculate semantic similarity based on meaning rather than exact text.
        
        Args:
            actual: Actual output string
            expected: Expected output string
            
        Returns:
            Tuple of (similarity_score, similarity_type)
        """
        # Normalize both strings
        actual_norm = actual.strip()
        expected_norm = expected.strip()
        
        # Extract numerical values from expressions like "5 + 4 = 9" vs "9"
        actual_numbers = re.findall(r'-?\d+\.?\d*', actual_norm)
        expected_numbers = re.findall(r'-?\d+\.?\d*', expected_norm)
        
        # If both have numbers, compare them
        if actual_numbers and expected_numbers:
            try:
                actual_vals = [float(num) for num in actual_numbers]
                expected_vals = [float(num) for num in expected_numbers]
                
                # Compare sets of numbers
                if set(actual_vals) == set(expected_vals):
                    return 1.0, "semantic"
                else:
                    # Partial credit for matching some numbers
                    matches = len(set(actual_vals) & set(expected_vals))
                    total_unique = len(set(actual_vals) | set(expected_vals))
                    similarity = matches / total_unique if total_unique > 0 else 0.0
                    return similarity, "semantic"
                    
            except ValueError:
                pass
        
        # Token-based similarity for general text
        actual_tokens = set(actual_norm.split())
        expected_tokens = set(expected_norm.split())
        
        if not actual_tokens and not expected_tokens:
            return 1.0, "semantic"
        
        # Calculate Jaccard similarity
        intersection = actual_tokens & expected_tokens
        union = actual_tokens | expected_tokens
        
        similarity = len(intersection) / len(union) if union else 0.0
        return similarity, "semantic"
    
    @staticmethod
    def structured_similarity(actual: Any, expected: Any) -> Tuple[float, str]:
        """
        Calculate similarity for structured data (dicts, lists, tuples).
        
        Args:
            actual: Parsed actual output
            expected: Parsed expected output
            
        Returns:
            Tuple of (similarity_score, similarity_type)
        """
        if type(actual) != type(expected):
            # Different types - compare string representations
            return SimilarityMetrics.string_similarity(str(actual), str(expected))
        
        if isinstance(actual, dict):
            return SimilarityMetrics._dict_similarity(actual, expected)
        elif isinstance(actual, (list, tuple)):
            return SimilarityMetrics._list_similarity(actual, expected)
        else:
            return SimilarityMetrics.string_similarity(str(actual), str(expected))
    
    @staticmethod
    def _dict_similarity(actual: dict, expected: dict) -> Tuple[float, str]:
        """Calculate similarity between dictionaries."""
        if not actual and not expected:
            return 1.0, "structured"
        
        all_keys = set(actual.keys()) | set(expected.keys())
        common_keys = set(actual.keys()) & set(expected.keys())
        
        if not all_keys:
            return 1.0, "structured"
        
        # Calculate similarity for each field
        field_similarities = []
        for key in all_keys:
            if key in common_keys:
                # Both have this key - compare values
                if isinstance(actual[key], (dict, list, tuple)) and isinstance(expected[key], (dict, list, tuple)):
                    sim, _ = SimilarityMetrics.structured_similarity(actual[key], expected[key])
                else:
                    sim, _ = SimilarityMetrics.string_similarity(str(actual[key]), str(expected[key]))
                field_similarities.append(sim)
            else:
                # Key exists in only one dict
                field_similarities.append(0.0)
        
        # Average similarity across all fields
        overall_similarity = sum(field_similarities) / len(field_similarities)
        return overall_similarity, "structured"
    
    @staticmethod
    def _list_similarity(actual: list, expected: list) -> Tuple[float, str]:
        """Calculate similarity between lists/tuples."""
        if not actual and not expected:
            return 1.0, "structured"
        
        # Convert to lists for uniform handling
        actual_list = list(actual)
        expected_list = list(expected)
        
        # If lengths are very different, lower similarity
        length_diff = abs(len(actual_list) - len(expected_list))
        max_len = max(len(actual_list), len(expected_list))
        length_penalty = length_diff / max_len if max_len > 0 else 0.0
        
        # Compare elements at same positions
        element_similarities = []
        min_len = min(len(actual_list), len(expected_list))
        
        for i in range(min_len):
            if isinstance(actual_list[i], (dict, list, tuple)) and isinstance(expected_list[i], (dict, list, tuple)):
                sim, _ = SimilarityMetrics.structured_similarity(actual_list[i], expected_list[i])
            else:
                sim, _ = SimilarityMetrics.string_similarity(str(actual_list[i]), str(expected_list[i]))
            element_similarities.append(sim)
        
        # Calculate overall similarity
        if element_similarities:
            element_similarity = sum(element_similarities) / len(element_similarities)
        else:
            element_similarity = 0.0
        
        # Combine element similarity with length penalty
        overall_similarity = element_similarity * (1.0 - length_penalty)
        return overall_similarity, "structured"
    
    @staticmethod
    def calculate_similarity(actual: str, expected: str) -> Tuple[float, str, bool]:
        """
        Calculate overall similarity between actual and expected outputs.
        
        Args:
            actual: Actual output string
            expected: Expected output string
            
        Returns:
            Tuple of (similarity_score, similarity_type, passed)
        """
        # Handle empty cases - no comparison possible
        if not actual and not expected:
            return 1.0, "exact", True
        
        # Handle cases where one is empty but other isn't
        if not actual or not expected:
            # If this is a no-test-case scenario, return None to indicate no measurement possible
            if actual.strip() == '' or expected.strip() == '':
                return None, "no_comparison", False
            return 0.0, "exact", False
        
        # Try numerical comparison first
        try:
            num_sim, _ = SimilarityMetrics.numerical_similarity(actual, expected)
            if num_sim >= 0.95:  # High numerical similarity
                return num_sim, "numerical", num_sim >= 0.95
        except:
            pass
        
        # Try structured data comparison
        try:
            import json
            import ast
            
            # Try to parse as JSON
            try:
                actual_parsed = json.loads(actual.strip())
                expected_parsed = json.loads(expected.strip())
                sim, sim_type = SimilarityMetrics.structured_similarity(actual_parsed, expected_parsed)
                return sim, sim_type, sim >= 0.95
            except json.JSONDecodeError:
                pass
            
            # Try to parse as Python literals
            try:
                actual_parsed = ast.literal_eval(actual.strip())
                expected_parsed = ast.literal_eval(expected.strip())
                sim, sim_type = SimilarityMetrics.structured_similarity(actual_parsed, expected_parsed)
                return sim, sim_type, sim >= 0.95
            except (ValueError, SyntaxError):
                pass
                
        except:
            pass
        
        # Fall back to string similarity
        str_sim, _ = SimilarityMetrics.string_similarity(actual, expected)
        
        # If string similarity is low, try semantic similarity
        if str_sim < 0.8:
            sem_sim, _ = SimilarityMetrics.semantic_similarity(actual, expected)
            if sem_sim > str_sim:
                return sem_sim, "semantic", sem_sim >= 0.95
        
        return str_sim, "string", str_sim >= 0.95
