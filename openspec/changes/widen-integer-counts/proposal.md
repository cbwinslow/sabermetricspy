# Proposal: Counts must not overflow

## Why
Metric expressions computed in the input's integer type. Basic Runs Created on 16-bit counts returned 4.1 instead of 826, and 16 of 141 metrics changed their answer for some 8, 16 or unsigned integer type, with no error.

## What Changes
1. `normalize_columns` stores integer count columns (`schema.COUNT_COLUMNS`) as signed 64-bit before deriving or computing anything.
2. A test over every registered metric, and ADR-0086.

## Capabilities
### New Capabilities
- `integer-width-safety`: results do not depend on the integer width of count columns.

## Impact
Behaviour change: integer count columns in returned frames are 64-bit. Other columns keep their types.
