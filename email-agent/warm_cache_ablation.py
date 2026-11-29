"""Ablation cache tool — thin wrapper over ``warm_cache``.

    python warm_cache_ablation.py                 # read-only coverage
    python warm_cache_ablation.py --fill-missing  # generate only missing runs

Conditions (all DeepSeek ``deepseek-chat`` via the official API):
  A  Full PIC      — ``prompts.subtext`` (shared with the PIC section)
  B  Generic       — ``prompts.ablation.ABLATION_SYSTEM_PROMPT``
  C  No framing    — ``prompts.ablation.NO_ANALYSIS_SYSTEM_PROMPT``
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from warm_cache import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], module_default=("subtext", "ablation_B_generic", "ablation_C_no_analysis")))
