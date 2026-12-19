"""Keep the Phase 2 runner, scoring and exports on the same dataset."""
import os
import re


def run_dir():
    name = os.getenv("P2_RUN_DIR")
    if name is not None:
        if not re.fullmatch(r"phase2_[a-z0-9][a-z0-9_-]*", name):
            raise ValueError("P2_RUN_DIR must be a folder name such as phase2_llm_tools")
        if os.getenv("P2_RERUN") == "1":
            raise ValueError("Select only one of P2_RUN_DIR and P2_RERUN")
        return name
    if os.getenv("P2_RECHECK", "").strip(","):
        return "phase2_recheck_config" if os.getenv("P2_CONFIG_ONLY") == "1" else "phase2_recheck"
    return "phase2_rerun" if os.getenv("P2_RERUN") == "1" else "phase2"
