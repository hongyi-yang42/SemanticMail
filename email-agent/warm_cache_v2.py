"""GPT-OSS 20B baseline cache tool — thin wrapper over ``warm_cache``.

    python warm_cache_v2.py                 # read-only coverage of the baseline
    python warm_cache_v2.py --fill-missing  # generate only missing baselines

Baseline replies come from ``openai/gpt-oss-20b`` via OpenRouter and need
``OPENROUTER_API_KEY``. The request construction lives in
``prompts.requests`` and is shared with the UI.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from warm_cache import main

if __name__ == "__main__":
    # Live calls only with --fill-missing (main() opts in then); importing
    # this module never authorizes anything.
    sys.exit(main(sys.argv[1:], module_default=("baseline_gptoss",)))
