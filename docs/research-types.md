# One method, five kinds of research

![Five research types with their required tests and frozen inputs, plus the full, light, pilot, and validation modes.](../assets/diagrams/08-research-types-and-modes.webp)

`burhan init --type ...` changes what the problem card must hold. The loop is the same.

| Type | Use it for | Success test (S) | Kill test (K) | Must-not-move (M) | What gets frozen and sealed |
| --- | --- | --- | --- | --- | --- |
| `empirical` | Experiments, machine learning, simulation | Beats the strongest baseline and the single-factor control by a stated margin | Measured where the mechanism acts | A number the change should leave alone | Evaluation script frozen; test data sealed |
| `analysis` | Analysing existing data | The effect on held-out data, with its interval | The pattern that would show the effect is an artefact | A placebo outcome or untouched subgroup | Analysis plan and script frozen; held-out split sealed |
| `build` | Engineering and benchmarks | A benchmark target against the best existing tool | The failure that would show the design is wrong | Behaviour that must not regress | Benchmark script frozen; benchmark inputs sealed |
| `math` | Proofs and conjectures | The statement proved, and how the proof is checked | A counterexample search over small cases, run by code | not required | Statement and checker frozen |
| `review` | Literature reviews | The question answered, with the grade of evidence | The finding that would overturn the conclusion | not required | Search protocol and inclusion rules frozen |

Notes by type:

- **Mathematics.** "Proved" means checked: by a proof assistant, or re-derived by a separate
  verifier who was not shown the proof first. Until then it is a conjecture with an argument.
  Run the counterexample search before trying to prove anything.
- **Reviews.** Log every search in `novelty.md`, including databases that returned nothing.
  Every cited source is logged as opened. A summary of an abstract is labelled as that.
- **Analysis.** Decide the test, the outcome and the exclusions before opening the held-out
  split. Report every analysis you ran, not the one that worked.
- **Light mode** (`--mode light`) asks for three searches at G1 in place of ten. Use it for
  quick loops with an automatic evaluator.
- **Pilot mode** (`--mode pilot`) is practice on a known result. It skips G1 and G2, its claim
  cannot rise above `claimed`, and it must say "method pilot".
- **Validation mode** (`--mode validation`) tests an existing claim under new conditions: a
  new data source, a world you did not design, an independent replication. Novelty was gated
  in the parent run, so G1 and G2 are skipped. Everything else applies, and the claim must
  name the claim it validates. This mode was added after the kit's first real use needed it.
- **Rehearsal.** Full and validation runs of the empirical, analysis and build types rehearse
  the evaluation on development data before the freeze (`burhan dry`). Light and pilot runs
  may, and are not made to.
