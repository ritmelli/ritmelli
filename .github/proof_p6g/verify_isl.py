import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def gh_raw(endpoint: str) -> bytes:
    out = subprocess.check_output(
        ["gh", "api", endpoint, "--jq", ".content"], text=True
    )
    return base64.b64decode(out)


def parse_isl(text: str) -> dict[str, dict[str, str]]:
    sections: dict[str, dict[str, str]] = {}
    cur = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = line[1:-1]
            sections.setdefault(cur, {})
            continue
        if "=" in raw_line and cur is not None:
            k, v = raw_line.split("=", 1)
            sections[cur][k.strip()] = v
    return sections


def parse_iss_messages(text: str) -> list[tuple[str, str, str]]:
    cur = None
    out = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = line[1:-1].lower()
            continue
        if cur == "messages" and "=" in raw_line:
            k, v = raw_line.split("=", 1)
            k = k.strip()
            lang, key = k.split(".", 1) if "." in k else ("", k)
            out.append((lang.lower(), key, v))
    return out


def placeholders(val: str) -> list[str]:
    return re.findall(r"%(?:[1-9n%]|(?:\.\d+)?[a-zA-Z])", val)


def main() -> None:
    out_dir = Path(os.environ["PROOF_OUT"])
    out_dir.mkdir(parents=True, exist_ok=True)

    pt_path = Path("installer/pt-BR.isl")
    raw_pt = pt_path.read_bytes()
    has_bom = raw_pt.startswith(b"\xef\xbb\xbf")
    text_pt = raw_pt.decode("utf-8")
    crlf_count = raw_pt.count(b"\r\n")
    bare_lf = raw_pt.replace(b"\r\n", b"").count(b"\n")
    bare_cr = raw_pt.replace(b"\r\n", b"").count(b"\r")
    line_count = len(text_pt.splitlines())

    inno_dir = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Inno Setup 6"
    installed_default = (inno_dir / "Default.isl").read_text(encoding="utf-8-sig")
    installed_pt = (inno_dir / "Languages" / "BrazilianPortuguese.isl").read_text(
        encoding="utf-8-sig"
    )

    upstream_default = gh_raw(
        "repos/jrsoftware/issrc/contents/Files/Default.isl?ref=is-6_7_3"
    ).decode("utf-8-sig")
    upstream_pt = gh_raw(
        "repos/jrsoftware/issrc/contents/Files/Languages/BrazilianPortuguese.isl?ref=is-6_7_3"
    ).decode("utf-8-sig")
    upstream_ids_pas = gh_raw(
        "repos/jrsoftware/issrc/contents/Projects/Src/Shared.SetupMessageIDs.pas?ref=is-6_7_3"
    ).decode("utf-8-sig")

    v070_raw = gh_raw(
        "repos/ritmelli/ritmelli-legado/contents/instalador/pt-BR.isl?ref=v0.7.0"
    )
    v070_has_bom = v070_raw.startswith(b"\xef\xbb\xbf")
    v070_text = v070_raw.decode("utf-8")

    # Compare installed vs upstream 6.7.3
    installed_matches_upstream_pt = (
        installed_pt.replace("\r\n", "\n") == upstream_pt.replace("\r\n", "\n")
    )
    installed_matches_upstream_def = (
        installed_default.replace("\r\n", "\n")
        == upstream_default.replace("\r\n", "\n")
    )

    # Compare installer/pt-BR.isl vs v0.7.0 after normalizing line endings
    matches_v070_normalized = (
        text_pt.replace("\r\n", "\n") == v070_text.replace("\r\n", "\n")
    )

    sec_pt = parse_isl(text_pt)
    sec_def = parse_isl(upstream_default)
    sec_off = parse_isl(upstream_pt)

    enum_block = upstream_ids_pas.split("TSetupMessageID = (", 1)[1].split(");", 1)[0]
    pas_ids = {
        t.strip().rstrip(",")[3:]
        for t in enum_block.splitlines()
        if t.strip().startswith("msg")
    }

    key_counts = {s: len(d) for s, d in sec_pt.items()}
    total_keys = sum(key_counts.values())

    missing_vs_def = {}
    extra_vs_def = {}
    missing_vs_off = {}
    extra_vs_off = {}
    for s in sorted(set(sec_pt) | set(sec_def) | set(sec_off)):
        k_pt = set(sec_pt.get(s, {}))
        k_def = set(sec_def.get(s, {}))
        k_off = set(sec_off.get(s, {}))
        if k_def - k_pt:
            missing_vs_def[s] = sorted(k_def - k_pt)
        if k_pt - k_def:
            extra_vs_def[s] = sorted(k_pt - k_def)
        if k_off - k_pt:
            missing_vs_off[s] = sorted(k_off - k_pt)
        if k_pt - k_off:
            extra_vs_off[s] = sorted(k_pt - k_off)

    msg_keys_pt = set(sec_pt.get("Messages", {}))
    missing_vs_pas = sorted(pas_ids - msg_keys_pt)
    extra_vs_pas = sorted(msg_keys_pt - pas_ids)

    # Check "pra" standalone occurrences
    pra_hits = []
    for s, d in sec_pt.items():
        for k, v in d.items():
            if re.search(r"\bpra\b", v, re.IGNORECASE):
                pra_hits.append(f"{s}.{k}={v}")

    # Check placeholders vs Default.isl (authoritative) and accelerators vs official BrazilianPortuguese.isl
    ph_mismatches = []
    ph_fixed_vs_off = []
    accel_mismatches = []
    for s in ("Messages", "CustomMessages"):
        for k, v in sec_pt[s].items():
            p_pt = sorted(placeholders(v))
            p_def = sorted(placeholders(sec_def[s][k]))
            p_off = sorted(placeholders(sec_off[s][k]))
            if p_pt != p_def:
                ph_mismatches.append(
                    {"section": s, "key": k, "pt": p_pt, "def": p_def, "off": p_off}
                )
            elif p_pt != p_off:
                ph_fixed_vs_off.append(
                    {"section": s, "key": k, "pt": p_pt, "def": p_def, "off": p_off}
                )
            has_acc_pt = "&" in v.replace("&&", "")
            has_acc_off = "&" in sec_off[s][k].replace("&&", "")
            if has_acc_pt != has_acc_off:
                accel_mismatches.append(
                    {
                        "section": s,
                        "key": k,
                        "pt": v,
                        "off": sec_off[s][k],
                    }
                )

    # Check ritmelli.iss wiring & overrides
    iss_text = Path("installer/ritmelli.iss").read_text(encoding="utf-8-sig")
    iss_pt_wired = 'Name: "pt"; MessagesFile: "pt-BR.isl"' in iss_text
    iss_msgs = parse_iss_messages(iss_text)
    pt_overrides = [(k, v) for lang, k, v in iss_msgs if lang == "pt"]
    repeated_overrides = []
    for k, v in pt_overrides:
        if sec_pt["Messages"].get(k) == v:
            repeated_overrides.append(k)

    # Compute exact diffs between official 6.7.3 BrazilianPortuguese.isl and installer/pt-BR.isl
    actual_diffs: dict[tuple[str, str], tuple[str, str]] = {}
    for s in ("LangOptions", "Messages", "CustomMessages"):
        for k, v_new in sec_pt[s].items():
            v_off = sec_off[s][k]
            if v_new != v_off:
                actual_diffs[(s, k)] = (v_off, v_new)

    # Fetch PR #1550 body and verify the corrections table
    pr_body = subprocess.check_output(
        ["gh", "pr", "view", "1550", "--repo", "ritmelli/ritmelli", "--json", "body", "-q", ".body"],
        text=True,
        encoding="utf-8",
    )
    table_start = pr_body.index("## Corrections from v0.7.0")
    table_section = pr_body[table_start:]
    next_h2 = table_section.find("\n## ", 1)
    if next_h2 != -1:
        table_section = table_section[:next_h2]

    table_rows: dict[tuple[str, str], tuple[str, str]] = {}
    duplicate_rows = []
    for line in table_section.splitlines():
        if not line.startswith("| `"):
            continue
        # split unescaped pipes
        parts = [p.strip() for p in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        assert len(parts) == 4, f"Unexpected table row columns: {line}"
        sec_name = parts[0].strip("`")
        msg_key = parts[1].strip("`")
        off_txt = parts[2].replace("\\|", "|")
        new_txt = parts[3].replace("\\|", "|")
        if (sec_name, msg_key) in table_rows:
            duplicate_rows.append((sec_name, msg_key))
        table_rows[(sec_name, msg_key)] = (off_txt, new_txt)

    missing_in_table = sorted(set(actual_diffs) - set(table_rows))
    extra_in_table = sorted(set(table_rows) - set(actual_diffs))
    mismatched_table_rows = []
    for key in sorted(set(actual_diffs) & set(table_rows)):
        if actual_diffs[key] != table_rows[key]:
            mismatched_table_rows.append(
                {
                    "key": list(key),
                    "expected_off": actual_diffs[key][0],
                    "table_off": table_rows[key][0],
                    "expected_new": actual_diffs[key][1],
                    "table_new": table_rows[key][1],
                }
            )

    report = {
        "pt_br_bytes": len(raw_pt),
        "pt_br_has_bom": has_bom,
        "v070_has_bom": v070_has_bom,
        "pt_br_lines": line_count,
        "pt_br_crlf": crlf_count,
        "pt_br_bare_lf": bare_lf,
        "pt_br_bare_cr": bare_cr,
        "installed_matches_upstream_pt": installed_matches_upstream_pt,
        "installed_matches_upstream_def": installed_matches_upstream_def,
        "matches_v070_normalized": matches_v070_normalized,
        "key_counts": key_counts,
        "total_keys": total_keys,
        "pas_ids_count": len(pas_ids),
        "missing_vs_def": missing_vs_def,
        "extra_vs_def": extra_vs_def,
        "missing_vs_off": missing_vs_off,
        "extra_vs_off": extra_vs_off,
        "missing_vs_pas": missing_vs_pas,
        "extra_vs_pas": extra_vs_pas,
        "pra_hits": pra_hits,
        "placeholder_mismatches_vs_default": ph_mismatches,
        "placeholder_fixed_vs_official_pt": ph_fixed_vs_off,
        "accelerator_mismatches": accel_mismatches,
        "iss_pt_wired": iss_pt_wired,
        "pt_overrides_count": len(pt_overrides),
        "pt_override_keys": [k for k, _ in pt_overrides],
        "repeated_overrides": repeated_overrides,
        "actual_diff_count": len(actual_diffs),
        "actual_diff_by_section": {
            s: sum(1 for sec, _ in actual_diffs if sec == s)
            for s in ("LangOptions", "Messages", "CustomMessages")
        },
        "table_row_count": len(table_rows),
        "duplicate_table_rows": duplicate_rows,
        "missing_in_table": [list(x) for x in missing_in_table],
        "extra_in_table": [list(x) for x in extra_in_table],
        "mismatched_table_rows": mismatched_table_rows,
    }

    (out_dir / "verify_isl.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))

    failures = []
    if has_bom:
        failures.append("pt-BR.isl has UTF-8 BOM")
    if bare_lf or bare_cr or crlf_count != 406 or line_count != 406:
        failures.append(f"line endings unexpected: lines={line_count} crlf={crlf_count} bare_lf={bare_lf} bare_cr={bare_cr}")
    if not installed_matches_upstream_pt or not installed_matches_upstream_def:
        failures.append("installed Inno Setup 6.7.3 .isl differs from upstream is-6_7_3")
    if not matches_v070_normalized:
        failures.append("pt-BR.isl does not match v0.7.0 after LF->CRLF normalization")
    if total_keys != 296 or missing_vs_def or extra_vs_def or missing_vs_off or extra_vs_off or missing_vs_pas or extra_vs_pas:
        failures.append("key parity failed")
    if pra_hits:
        failures.append(f"pra occurrences found: {pra_hits}")
    if ph_mismatches or accel_mismatches:
        failures.append(f"placeholder/accelerator mismatch: ph={ph_mismatches} accel={accel_mismatches}")
    if not iss_pt_wired or len(pt_overrides) != 8 or repeated_overrides:
        failures.append("ritmelli.iss wiring or override check failed")
    if len(actual_diffs) != 174 or len(table_rows) != 174 or duplicate_rows or missing_in_table or extra_in_table or mismatched_table_rows:
        failures.append("PR body corrections table mismatch")

    if failures:
        print("FAILURES:", failures, file=sys.stderr)
        sys.exit(1)
    print("ALL STATIC ISL AND TABLE CHECKS PASSED")


if __name__ == "__main__":
    main()
