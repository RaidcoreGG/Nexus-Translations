"""Validates the locale files of Nexus-Translations.

Run from the repository root: python .github/scripts/validate.py
Exits with 1 if an error was found. Warnings and missing translations do not fail the run.
"""

import json
import os
import re
import sys

ROLES = ("DisplayStrings", "GameBinds", "InputBinds")
REFERENCE = "en"
PLACEHOLDER = re.compile(r"%[a-zA-Z]|\{\d+\}")
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
CPP_KEYWORDS = {
    "alignas", "alignof", "and", "asm", "auto", "bool", "break", "case", "catch", "char", "class", "const", "constexpr",
    "continue", "default", "delete", "do", "double", "else", "enum", "explicit", "export", "extern", "false", "float",
    "for", "friend", "goto", "if", "inline", "int", "long", "mutable", "namespace", "new", "noexcept", "not", "nullptr",
    "operator", "or", "private", "protected", "public", "register", "return", "short", "signed", "sizeof", "static",
    "struct", "switch", "template", "this", "throw", "true", "try", "typedef", "typename", "union", "unsigned", "using",
    "virtual", "void", "volatile", "while", "xor",
}

errors = 0
warnings = 0
in_actions = os.environ.get("GITHUB_ACTIONS") == "true"


def report(level, path, message):
    global errors, warnings

    if level == "error":
        errors += 1
    else:
        warnings += 1

    if in_actions:
        print(f"::{level} file={path}::{message}")
    else:
        print(f"{level.upper()}: {path}: {message}")


def reject_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def load(path):
    try:
        with open(path, "rb") as f:
            raw = f.read()
        if raw.startswith(b"\xef\xbb\xbf"):
            report("error", path, "File starts with a UTF-8 BOM; save it as UTF-8 without BOM.")
            raw = raw[3:]
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicates)
    except (UnicodeDecodeError, ValueError) as ex:
        report("error", path, f"Not valid UTF-8 JSON: {ex}")
        return None

    if not isinstance(data, dict):
        report("error", path, "The root must be an object.")
        return None

    for field in ("Identifier", "DisplayName"):
        if not isinstance(data.get(field), str) or not data[field]:
            report("error", path, f'"{field}" must be a non-empty string.')
            return None

    texts = data.get("Texts")
    if not isinstance(texts, dict):
        report("error", path, '"Texts" must be an object.')
        return None

    # Nested objects become dotted keys, the same way Nexus reads them.
    flat = {}

    def flatten(node, prefix):
        for key, value in node.items():
            full = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                if not flatten(value, full):
                    return False
            elif isinstance(value, str):
                if full in flat:
                    report("error", path, f"{full}: defined twice (as a dotted key and nested).")
                    return False
                flat[full] = value
            else:
                report("error", path, f"{full}: the value must be a string or an object.")
                return False
        return True

    if not flatten(texts, ""):
        return None

    data["Texts"] = flat

    unknown = set(data) - {"Identifier", "DisplayName", "Texts"}
    if unknown:
        report("warning", path, f"Unknown fields are ignored: {', '.join(sorted(unknown))}.")

    return data


def placeholders(text):
    return sorted(PLACEHOLDER.findall(text))


def main():
    languages = sorted(
        name for name in os.listdir(".")
        if os.path.isdir(name) and not name.startswith(".")
    )

    locales = {}
    for lang in languages:
        files = {}
        for entry in sorted(os.listdir(lang)):
            path = f"{lang}/{entry}"
            role = entry[: -len(".json")] if entry.endswith(".json") else None

            if role not in ROLES:
                report("error", path, f"Unexpected file; a language folder only holds {', '.join(r + '.json' for r in ROLES)}.")
                continue

            data = load(path)
            if data is not None:
                files[role] = (path, data)

        identities = {(data["Identifier"], data["DisplayName"]) for _, data in files.values()}
        if len(identities) > 1:
            for path, data in files.values():
                report("error", path, f'Identifier and DisplayName must match the other files in "{lang}" (found "{data["Identifier"]}", "{data["DisplayName"]}").')

        locales[lang] = files

    reference = locales.get(REFERENCE, {})
    for role in ROLES:
        if role not in reference:
            report("error", f"{REFERENCE}/{role}.json", "The English file is missing; every role needs one.")

    # English display string keys become C++ names in Nexus (Strings::Area::Name), so they must be valid identifiers.
    en_display = f"{REFERENCE}/DisplayStrings.json"
    for key in reference.get("DisplayStrings", (None, {"Texts": {}}))[1]["Texts"]:
        segments = key.split(".")
        if len(segments) < 2:
            report("error", en_display, f'{key}: must be inside an area, e.g. "Common": {{ "{key}": ... }}.')
            continue

        bad = [s for s in segments if not IDENTIFIER.match(s) or s in CPP_KEYWORDS]
        if bad:
            report("error", en_display, f"{key}: {', '.join(bad)} is not usable as a C++ name (letters, digits, _; no keywords).")

    summary = []
    for lang, files in locales.items():
        missing = 0
        total = 0

        for role in ROLES:
            if role not in reference:
                continue

            ref_texts = reference[role][1]["Texts"]
            total += len(ref_texts)

            if role not in files:
                missing += len(ref_texts)
                continue

            path, data = files[role]
            texts = data["Texts"]

            for key, value in texts.items():
                if "##" in value:
                    report("error", path, f'{key}: contains "##"; ImGui ids are added by Nexus, not stored in a translation.')

                if key not in ref_texts:
                    if lang != REFERENCE:
                        report("warning", path, f"{key}: not in the English file; remove it unless Nexus still uses this key.")
                    continue

                if lang == REFERENCE:
                    continue

                if not value.strip():
                    report("warning", path, f"{key}: empty translation; remove the key to fall back to English.")

                expected = placeholders(ref_texts[key])
                found = placeholders(value)
                if expected != found:
                    report("error", path, f"{key}: placeholders {found} do not match English {expected}.")

                if "??" in value and "??" not in ref_texts[key]:
                    report("warning", path, f'{key}: contains "??", possibly a broken encoding.')

            missing += sum(1 for key in ref_texts if key not in texts)

        summary.append((lang, missing, total))

    print()
    print("Missing translations (fall back to English):")
    for lang, missing, total in summary:
        print(f"  {lang}: {missing} of {total}")

    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as f:
            f.write("| Language | Missing | Total |\n|---|---|---|\n")
            for lang, missing, total in summary:
                f.write(f"| {lang} | {missing} | {total} |\n")

    print()
    print(f"{errors} error(s), {warnings} warning(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
