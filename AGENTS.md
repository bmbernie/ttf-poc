# Regression testing

Back each behavior change or bug fix with a regression that exercises the affected behavior. For a bug, reproduce the failure first and confirm the test passes with the fix. Include recovery and the next interaction for stateful changes.

Run `python -m tests.check_regressions` before pushing. For changes to Hangar Live, also run `python -m tests.check_regressions --wad` when local E1M1 data is available. Report any failing or unrun checks. Keep the playable page script-free and diagnostic recording isolated. Keep WADs, locally packed fonts, saves and diagnostic traces out of commits.

Put each demo's code and assets in its own top-level folder. Keep shared helpers in `shared/` and tests, diagnostics and test dependencies in `tests/`. Update the launcher, links and tests together when moving files.
