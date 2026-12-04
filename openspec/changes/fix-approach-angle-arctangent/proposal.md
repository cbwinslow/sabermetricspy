# Proposal: Fix the approach-angle arctangent

## Why
VAA and HAA were badly wrong at steep angles and counted rows whose flight cannot be solved (ADR-0082).

## What Changes
1. Argument reduction before the series; unsolvable rows are not counted; VAA formula string sign corrected.
2. Accuracy, property, backend and edge tests.

## Capabilities
### New Capabilities
- `approach-angle-accuracy`: VAA and HAA are exact to a stated tolerance at any angle.

## Impact
Bug fix. Values change only for steep or unsolvable rows and below 0.001 degrees elsewhere.
