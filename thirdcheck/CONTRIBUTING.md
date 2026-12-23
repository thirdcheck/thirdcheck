# Contributing

Start with a narrowly scoped audit assertion and describe who uses it, the population unit, required evidence and human judgment boundary. Open-source contributions should contain synthetic or de-identified fixtures, never customer records or proprietary workpapers.

For a new procedure, add an ID and source mapping, objective, applicability, required data, concrete steps, automation class, population potential and limits. A procedure without an executor must remain `procedure_only`; listing it must never imply it was tested.

For an executable rule, include meaningful cases for the expected exception, expected non-exception, missing evidence, exclusions, time boundaries and conflicting records. Demonstrate why absent data cannot become a clean result. Validate the normalization assumptions and retain event-time history. Run `python3 -m unittest discover -s tests -v` and the synthetic CLI example.

Legal changes need primary authority, publication and effective dates, an explanation of affected scenarios and a new pack version. Before a production release, obtain independent legal/domain review and technical review; the repository does not currently provide signed approval infrastructure. Preserve existing packs for historical reproduction rather than changing the meaning of a released pack in place.

The generated human-readable catalog should stay aligned with the JSON pack. Changes to the current prototype's regulatory scope should update the README, legal notes and example expectations. Do not assert exhaustive coverage, production readiness or full-population assurance without corresponding evidence.
