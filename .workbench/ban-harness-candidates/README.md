# Ban Harness Candidates

Use this folder for repeated `do not do this` patterns that should become an
explicit validator, guardrail, or block harness.

Typical examples:

- forbidden restart paths
- public/private boundary leaks
- order or broker actions that must stay blocked
- stale workflow steps that should fail loudly instead of being retried

These files are still candidates. Do not promote them into always-on validators,
tests, or project rules without explicit approval.
