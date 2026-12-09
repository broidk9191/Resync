"""Optional AI features (Claude via the Anthropic API).

* extract - read line items from estimate PDFs, including scanned ones
* review  - suggest code / documentation considerations for the contractor to verify

AI never does the money math: amounts it reads are re-checked in code, and
gaps/totals are always computed by the deterministic pipeline.
"""
