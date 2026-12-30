"""Small, dependency-free data contracts for CSV-based analytics."""
from .core import ContractError, load_contract, validate_csv
from .bundle import BundleError, create_bundle, verify_bundle

__all__ = ["ContractError", "load_contract", "validate_csv", "BundleError", "create_bundle", "verify_bundle"]
__version__ = "0.2.0"
