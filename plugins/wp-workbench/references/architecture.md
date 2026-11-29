# Architecture

Diagnose concrete coupling, responsibility or testability pressure before adding a design pattern. Read the repository's current boundaries and existing APIs. Prefer the smallest change that meets the requirement and failure behavior. Do not impose containers, interfaces, inheritance or a minimum number of classes on a small plugin. Preserve compatibility obligations and persistence ownership. Separate external effects from core decisions when it makes the code easier to verify. Document a tradeoff when it materially affects a reviewer.

Adapted from Pirategoat guidance at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`; see `THIRD_PARTY_NOTICES.md`.
