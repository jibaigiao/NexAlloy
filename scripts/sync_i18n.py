#!/usr/bin/env python3
"""Check and optionally auto-translate Simplified Chinese (zh-rCN) localization for NexAlloy.

Covers:
1. Kotlin patch names & descriptions -> app/src/main/assets/nexalloy/i18n/zh-rCN.json
2. Android XML resources (values/*.xml) -> app/src/main/res/values-zh-rCN/*.xml

Uses only Python 3 standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "app" / "src" / "main" / "java" / "io" / "github" / "nexalloy"
RES_EN_DIR = ROOT / "app" / "src" / "main" / "res" / "values"
RES_ZH_DIR = ROOT / "app" / "src" / "main" / "res" / "values-zh-rCN"
PATCH_I18N_FILE = ROOT / "app" / "src" / "main" / "assets" / "nexalloy" / "i18n" / "zh-rCN.json"

XML_FILES_TO_CHECK = ("xp_strings.xml", "initialization_strings.xml")
NON_TRANSLATABLE_XML_KEYS = {
    "app_name",
    "application_name",
    "morphe_settings",
    "piko_settings",
    "app_launcher_name",
    "patch_failure_version",
    "patch_failure_module_version",
}

DEFAULT_COMMENT = (
    "Simplified Chinese translations for NexAlloy patch titles and descriptions. "
    "Internal patch keys in Kotlin stay in English for SharedPreferences and upstream sync compatibility."
)


def read_string_expr(text: str, start: int) -> Tuple[str, int]:
    """Parse concatenated Kotlin string literals starting at `start`."""
    parts: List[str] = []
    n = len(text)
    i = start
    while i < n:
        while i < n and text[i] in " \t\r\n+":
            i += 1
        if i < n and text[i] == '"':
            if text.startswith('"""', i):
                end = text.find('"""', i + 3)
                if end == -1:
                    break
                parts.append(text[i + 3 : end])
                i = end + 3
            else:
                j = i + 1
                buf: List[str] = []
                while j < n and text[j] != '"':
                    if text[j] == "\\" and j + 1 < n:
                        esc = text[j + 1]
                        buf.append(
                            {
                                "n": "\n",
                                "t": "\t",
                                "r": "\r",
                                '"': '"',
                                "\\": "\\",
                                "'": "'",
                                "$": "$",
                            }.get(esc, "\\" + esc)
                        )
                        j += 2
                    else:
                        buf.append(text[j])
                        j += 1
                parts.append("".join(buf))
                i = j + 1
            k = i
            while k < n and text[k] in " \t\r\n":
                k += 1
            if k < n and text[k] == "+":
                i = k + 1
                continue
            break
        else:
            break
    return "".join(parts), i


def extract_patches(src_dir: Path) -> Tuple[Set[str], Set[str]]:
    """Extract all unique user-facing patch names and descriptions from Kotlin sources."""
    names: Set[str] = set()
    descriptions: Set[str] = set()
    pattern = re.compile(r"\b(?:patch|create\w*Patch)\s*\(")

    for kt_file in sorted(src_dir.rglob("*.kt")):
        content = kt_file.read_text(encoding="utf-8")
        for match in pattern.finditer(content):
            start = match.end()
            depth = 1
            i = start
            in_str = False
            in_triple = False
            while i < len(content) and depth > 0:
                ch = content[i]
                if in_triple:
                    if content.startswith('"""', i):
                        in_triple = False
                        i += 3
                        continue
                elif in_str:
                    if ch == "\\":
                        i += 2
                        continue
                    if ch == '"':
                        in_str = False
                else:
                    if content.startswith('"""', i):
                        in_triple = True
                        i += 3
                        continue
                    if ch == '"':
                        in_str = True
                    elif ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                i += 1
            args = content[start : i - 1]
            nm = re.search(r"\bname\s*=\s*", args)
            name = read_string_expr(args, nm.end())[0] if nm else ""
            dm = re.search(r"\bdescription\s*=\s*", args)
            desc = read_string_expr(args, dm.end())[0] if dm else ""
            if name and not name.startswith("<"):
                names.add(name)
                if desc:
                    descriptions.add(desc)
    return names, descriptions


def load_patch_json(path: Path) -> Dict[str, Dict[str, str]]:
    if not path.exists():
        return {"_comment": DEFAULT_COMMENT, "names": {}, "descriptions": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("names"), dict) or not isinstance(data.get("descriptions"), dict):
        raise ValueError(f"Invalid schema in {path}")
    return data


def save_patch_json(path: Path, data: Dict) -> None:
    ordered = {
        "_comment": data.get("_comment", DEFAULT_COMMENT),
        "names": dict(sorted(data["names"].items(), key=lambda kv: kv[0])),
        "descriptions": dict(sorted(data["descriptions"].items(), key=lambda kv: kv[0])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse_xml_strings(path: Path) -> Dict[str, str]:
    if not path.exists():
        return {}
    tree = ET.parse(path)
    root = tree.getroot()
    result: Dict[str, str] = {}
    for elem in root.findall("string"):
        key = elem.attrib.get("name")
        if key:
            result[key] = elem.text or ""
    return result


def escape_android_xml(value: str) -> str:
    """Escape text safely for Android strings.xml."""
    text = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # Escape unescaped single quotes
    text = re.sub(r"(?<!\\)'", r"\\'", text)
    return text


def upsert_xml_strings(en_path: Path, zh_path: Path, updates: Dict[str, str]) -> None:
    if not updates:
        return
    en_keys = list(parse_xml_strings(en_path).keys())
    zh_map = parse_xml_strings(zh_path)
    zh_map.update(updates)
    lines = ["<resources>"]
    seen: Set[str] = set()
    for key in en_keys:
        if key in zh_map:
            lines.append(f'    <string name="{key}">{escape_android_xml(zh_map[key])}</string>')
            seen.add(key)
    for key, val in zh_map.items():
        if key not in seen:
            lines.append(f'    <string name="{key}">{escape_android_xml(val)}</string>')
    lines.append("</resources>")
    zh_path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(lines) + "\n"
    # Verify XML parses cleanly before overwriting
    ET.fromstring(content)
    zh_path.write_text(content, encoding="utf-8")


def check_xml_resources() -> Dict[str, Dict[str, str]]:
    """Return missing XML keys per file: {filename: {key: english_value}}."""
    missing: Dict[str, Dict[str, str]] = {}
    for filename in XML_FILES_TO_CHECK:
        en_map = parse_xml_strings(RES_EN_DIR / filename)
        zh_map = parse_xml_strings(RES_ZH_DIR / filename)
        file_missing = {
            k: v
            for k, v in en_map.items()
            if k not in zh_map and k not in NON_TRANSLATABLE_XML_KEYS
        }
        if file_missing:
            missing[filename] = file_missing
    return missing


def extract_placeholders(text: str) -> List[str]:
    return sorted(re.findall(r"%(?:\d+\$)?[sdifuxXo]|\\n", text))


def translate_batch(items: List[str], kind: str) -> Optional[Dict[str, str]]:
    """Translate strings via an OpenAI-compatible Chat Completions endpoint."""
    api_key = os.environ.get("TRANSLATE_API_KEY", "").strip()
    if not api_key or not items:
        return None
    api_url = os.environ.get("TRANSLATE_API_URL", "https://api.openai.com/v1/chat/completions").strip()
    model = os.environ.get("TRANSLATE_MODEL", "gpt-4o-mini").strip()

    system_prompt = (
        "You are a professional Android/Xposed module localizer. "
        "Translate the given JSON array of English UI strings into natural, concise Simplified Chinese (zh-rCN). "
        "Keep brand/product names (YouTube, Shorts, SponsorBlock, DeArrow, Morphe, ReVanced, Piko, NewX, X, "
        "Reddit, Google Photos, Pixel, DCIM, HDR, VP9, AV1, GIF, AI, AiSList, Grok, Premium, Plus, Peak, "
        "Nightly, NexAlloy, LSPosed, Xposed, GitHub, URL, t.co, fxtwitter) untranslated where natural. "
        "Preserve all format placeholders like %1$s, %2$d, and literal \\n exactly. "
        "Return ONLY a valid JSON object mapping each original English string (exact key) to its Chinese translation."
    )
    user_payload = json.dumps({"category": kind, "strings": items}, ensure_ascii=False)
    body = json.dumps(
        {
            "model": model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_payload},
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        api_url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "NexAlloy-i18n-sync/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            resp_data = json.loads(resp.read().decode("utf-8"))
        raw = resp_data["choices"][0]["message"]["content"].strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S)
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return None
        valid: Dict[str, str] = {}
        for item in items:
            translated = parsed.get(item)
            if (
                isinstance(translated, str)
                and translated.strip()
                and extract_placeholders(translated) == extract_placeholders(item)
            ):
                valid[item] = translated.strip()
        return valid
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as exc:
        print(f"[warn] Auto-translation failed for {kind}: {exc}", file=sys.stderr)
        return None


def build_report(
    total_names: int,
    total_descs: int,
    missing_names: List[str],
    missing_descs: List[str],
    stale_names: List[str],
    stale_descs: List[str],
    missing_xml: Dict[str, Dict[str, str]],
    translated_count: int,
) -> str:
    lines = ["## NexAlloy 汉化同步检查报告", ""]
    lines.append(f"- 补丁名称覆盖：{total_names - len(missing_names)}/{total_names}")
    lines.append(f"- 补丁描述覆盖：{total_descs - len(missing_descs)}/{total_descs}")
    if translated_count > 0:
        lines.append(f"- 本次自动翻译新增/补全：{translated_count} 条")
    total_missing_xml = sum(len(v) for v in missing_xml.values())
    lines.append(f"- 缺失 XML 字符串：{total_missing_xml} 条")
    lines.append("")

    if not missing_names and not missing_descs and not missing_xml:
        lines.append("所有补丁名称、描述及 XML 字符串均已完成简体中文汉化。")
    else:
        if missing_names:
            lines.append(f"### 待汉化补丁名称 ({len(missing_names)})")
            for name in missing_names:
                lines.append(f"- `{name}`")
            lines.append("")
        if missing_descs:
            lines.append(f"### 待汉化补丁描述 ({len(missing_descs)})")
            for desc in missing_descs:
                lines.append(f"- `{desc}`")
            lines.append("")
        if missing_xml:
            lines.append("### 待汉化 XML 资源")
            for filename, kv in missing_xml.items():
                lines.append(f"- **{filename}**:")
                for k, v in kv.items():
                    lines.append(f"  - `{k}`: `{v}`")
            lines.append("")

    if stale_names or stale_descs:
        lines.append(f"### 可清理的过期条目（上游已移除，使用 `--prune` 可清理）")
        for n in stale_names:
            lines.append(f"- name: `{n}`")
        for d in stale_descs:
            lines.append(f"- desc: `{d}`")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Check and sync NexAlloy zh-rCN translations.")
    parser.add_argument("--translate", action="store_true", help="Auto-translate missing entries via OpenAI-compatible API.")
    parser.add_argument("--prune", action="store_true", help="Remove stale entries from zh-rCN.json.")
    parser.add_argument("--check", action="store_true", help="Exit with code 1 if any translation is missing.")
    parser.add_argument("--report", type=Path, help="Write Markdown summary report to this path.")
    args = parser.parse_args()

    extracted_names, extracted_descs = extract_patches(SRC_DIR)
    data = load_patch_json(PATCH_I18N_FILE)
    names_map: Dict[str, str] = data["names"]
    descs_map: Dict[str, str] = data["descriptions"]

    missing_names = sorted(extracted_names - names_map.keys())
    missing_descs = sorted(extracted_descs - descs_map.keys())
    stale_names = sorted(names_map.keys() - extracted_names)
    stale_descs = sorted(descs_map.keys() - extracted_descs)
    missing_xml = check_xml_resources()

    translated_count = 0
    json_changed = False

    if args.translate and os.environ.get("TRANSLATE_API_KEY", "").strip():
        if missing_names:
            res = translate_batch(missing_names, "patch_names")
            if res:
                names_map.update(res)
                translated_count += len(res)
                json_changed = True
                missing_names = sorted(extracted_names - names_map.keys())
        if missing_descs:
            res = translate_batch(missing_descs, "patch_descriptions")
            if res:
                descs_map.update(res)
                translated_count += len(res)
                json_changed = True
                missing_descs = sorted(extracted_descs - descs_map.keys())
        for filename, kv in list(missing_xml.items()):
            en_values = list(kv.values())
            res = translate_batch(en_values, f"xml:{filename}")
            if res:
                updates = {k: res[v] for k, v in kv.items() if v in res}
                if updates:
                    upsert_xml_strings(RES_EN_DIR / filename, RES_ZH_DIR / filename, updates)
                    translated_count += len(updates)
        missing_xml = check_xml_resources()

    if args.prune and (stale_names or stale_descs):
        for n in stale_names:
            names_map.pop(n, None)
        for d in stale_descs:
            descs_map.pop(d, None)
        stale_names, stale_descs = [], []
        json_changed = True

    if json_changed:
        data["names"] = names_map
        data["descriptions"] = descs_map
        save_patch_json(PATCH_I18N_FILE, data)

    report = build_report(
        total_names=len(extracted_names),
        total_descs=len(extracted_descs),
        missing_names=missing_names,
        missing_descs=missing_descs,
        stale_names=stale_names,
        stale_descs=stale_descs,
        missing_xml=missing_xml,
        translated_count=translated_count,
    )
    print(report)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding="utf-8")

    # Emit GitHub Actions outputs when running inside Actions
    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        has_missing = bool(missing_names or missing_descs or missing_xml)
        with open(gh_output, "a", encoding="utf-8") as fh:
            fh.write(f"has_missing={'true' if has_missing else 'false'}\n")
            fh.write(f"translated_count={translated_count}\n")
            fh.write(f"json_changed={'true' if json_changed else 'false'}\n")

    if args.check and (missing_names or missing_descs or missing_xml):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
