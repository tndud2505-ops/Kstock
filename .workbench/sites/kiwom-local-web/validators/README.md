# kiwom-local-web validators

`validate_local_web_service.ps1` checks that:

- `/autotrade` is the only active local route;
- short-term and long-term engine console files exist;
- the removed local public-safe route tree stays absent;
- the local app manifest starts at `/autotrade` and describes only the engine console;
- stale navigation to removed local routes does not return.

The validator is source-only and does not call a broker or operate an engine.
