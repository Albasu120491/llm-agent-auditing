# Invalid derived analysis — do not cite

The v1 OpenHands aggregation counted normal assistant final messages without tool calls as `steps_missing_action`, while dividing by the number of tool-result messages. This mixes message types and denominators. It is not a valid evidence-missingness measure.

The raw public and gold files were not changed. A corrected v2 analysis separates normal assistant termination from tool-result field absence. Semantic execution missingness counts are unaffected, but the corrected output remains the only citable version.
