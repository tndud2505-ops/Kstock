# Build Validation Notes

Current workbench work has no separate compile/build step.

Use:

- `python -m unittest tests.test_workbench_scripts -v`

Interpretation:

- this is the closest thing to a build gate for the workbench scripts right now
- if the helper or validator interface drifts, this should fail first
