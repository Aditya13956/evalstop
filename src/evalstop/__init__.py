"""evalstop: stop paying for AI evals once the answer is clear."""
from .core import Gate, Result
from .runner import compare

__version__ = "0.1.0"
__all__ = ["Gate", "Result", "compare", "__version__"]
