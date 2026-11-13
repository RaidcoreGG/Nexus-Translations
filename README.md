# Nexus-Translations
This repository contains all the language files for Nexus.

Each language has its own folder (e.g. `en`) with one file per role:
- `DisplayStrings`: texts shown in the Nexus UI.
- `GameBinds`: names and categories of the Guild Wars 2 game binds.
- `InputBinds`: names of the Nexus input binds (`KB_*`).

Every file has the same layout: `Identifier` (language id, e.g. `en`), `DisplayName` and `Texts`. Missing files or keys fall back to English.

Keep placeholders such as `%d`, `%s` or `{0}` exactly as in the English text; Nexus fills them in. Every pull request is checked automatically, and you can run the same check locally with `python .github/scripts/validate.py`.
