# Build Validation Notes

Current thin harness work has no separate compile/build step.

Use:

- `python -m unittest tests.test_thin_harness_scripts -v`

Interpretation:

- this is the closest thing to a build gate for the harness scripts right now
- if the helper or validator interface drifts, this should fail first
