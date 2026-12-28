"""Subnet Gauntlet: local stress-testing for Bittensor incentive mechanisms."""

from .core import (
    MECHANISM_VARIANTS,
    Mechanism,
    Scenario,
    ScenarioError,
    compare_mechanisms,
    expand_scenario,
    load_scenario,
    simulate,
    sweep_parameter,
    validate_scenario,
)

__version__ = "0.3.0"
__all__ = [
    "MECHANISM_VARIANTS",
    "Mechanism",
    "Scenario",
    "ScenarioError",
    "compare_mechanisms",
    "expand_scenario",
    "load_scenario",
    "simulate",
    "sweep_parameter",
    "validate_scenario",
    "__version__",
]
