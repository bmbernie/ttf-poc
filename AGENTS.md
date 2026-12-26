# Regression testing

Back each behavior change or bug fix with a regression that exercises the affected behavior. For a bug, reproduce the failure first and confirm the test passes with the fix. Include recovery and the next interaction for stateful changes.

Run `python check_regressions.py` before pushing. For changes to Hangar Live, also run `python check_regressions.py --wad` when local E1M1 data is available. Report any failing or unrun checks. Keep the playable page script-free and diagnostic recording isolated. Keep WADs, locally packed fonts, saves and diagnostic traces out of commits.

Put each demo's code and assets in its own folder under `demos/`. Update the launcher, links and tests together when moving files.
