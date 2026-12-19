"""evalstop: stop paying for AI evals once the answer is clear."""
from .core import Gate, Result, examples_needed
from .runner import compare

__version__ = "0.2.0"
__all__ = ["Gate", "Result", "compare", "examples_needed", "__version__"]
