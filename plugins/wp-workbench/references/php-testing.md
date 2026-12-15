# Php Testing

Follow [unit test guidance](test-writing.md), including repository conventions and the available unit-testing plugin's skill, before writing, changing or reviewing tests.

Read repository test-writing guidance first. Use its PHPUnit version, bootstrap, base classes, factories and fixture cleanup. Name the realistic regression each test catches. Exercise public behavior and the actual changed path with strict value/type assertions. Use data providers for genuinely parallel cases and real collaborators where practical. Existing repository seams may be appropriate for external services; explain any substitution and what remains untested. Persistence tests may require direct API or database operations, so do not universally ban them. Restore hooks, globals, options and created data according to suite conventions. Run the documented focused command and report an infrastructure failure separately from a product failure.

Adapted from Pirategoat guidance at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`; see `THIRD_PARTY_NOTICES.md`.
