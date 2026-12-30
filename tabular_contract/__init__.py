"""Small, dependency-free data contracts for CSV-based analytics."""
from .core import ContractError, load_contract, validate_csv

__all__ = ["ContractError", "load_contract", "validate_csv"]
__version__ = "0.1.0"
