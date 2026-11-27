"""Verification checks (ported from the MVP). Each result carries a plain-language explanation."""

CHECK_TYPES = {"not_empty", "contains_any", "contains_all", "not_contains", "max_length", "min_length"}


def _terms(value) -> list[str]:
    return [s.strip().lower() for s in str(value or "").split(",") if s.strip()]


def run_checks(text: str, checks: list[dict]) -> dict:
    results = []
    low = text.lower()
    for c in checks:
        t, v = c["type"], c.get("value")
        if t == "not_empty":
            ok = bool(text.strip())
            detail = "The answer isn't empty" if ok else "The answer is empty"
        elif t == "contains_any":
            found = [x for x in _terms(v) if x in low]
            ok = bool(found)
            detail = f"Found {', '.join(found)}" if ok else f"None of these were found: {', '.join(_terms(v))}"
        elif t == "contains_all":
            missing = [x for x in _terms(v) if x not in low]
            ok = not missing
            detail = "All required words are there" if ok else f"Missing: {', '.join(missing)}"
        elif t == "not_contains":
            found = [x for x in _terms(v) if x in low]
            ok = not found
            detail = "No forbidden words" if ok else f"Contains words it shouldn't: {', '.join(found)}"
        elif t == "max_length":
            n = int(v or 0)
            ok = len(text) <= n
            detail = f"{len(text)} characters (limit {n})"
        elif t == "min_length":
            n = int(v or 0)
            ok = len(text) >= n
            detail = f"{len(text)} characters (needs at least {n})"
        else:
            ok, detail = False, f"Unknown check '{t}'"
        results.append({"type": t, "value": v, "passed": ok, "detail": detail})
    return {"passed": all(r["passed"] for r in results), "checks": results}
