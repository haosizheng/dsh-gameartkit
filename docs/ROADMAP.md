# Roadmap

This is a direction, not a schedule or a promise. v0.1.0 is an initial public preview; the items below describe work that would make it more useful without changing its scope.

## Near term

- **Public release and feedback.** Publish the package from a public repository, keep the clean-profile tarball install path documented, and collect feedback from real mini-game and Canvas integrations.
- **More synthetic examples.** Add small, self-authored demos covering other common layouts (a standalone HUD screen, a modal over live gameplay, a DOM/canvas hybrid) so users can see where the workflow fits and where it does not.
- **Sharper diagnostics.** Improve `check` messages and the preview QA report where real usage shows ambiguity, keeping metrics descriptive rather than pretending to be an automatic pass/fail score.
- **Documentation.** Add a short walkthrough of one example from raw art to spec and in-place implementation, with the measured numbers visible.

## Later, if there is demand

- Reusable measurement helpers for common pixel operations, only if they stay deterministic and keep Pillow/numpy as the base.
- Optional preview aids such as clearer side-by-side inspection or configurable masks; any such change must remain opt-in and must not hide raw differences.
- Additional locale translations and a lightweight showcase page generated from the existing examples.

## Not planned

- Full-auto screenshot-to-game generation or a generic replacement for screenshot-to-HTML tools.
- Training or fine-tuning models on users' artwork.
- Letting an agent silently resolve design conflicts, invent missing assets/copy, or close `openIssues` from a low pixel-difference score.
- Claiming device, interaction, or gameplay verification from a static preview comparison.
