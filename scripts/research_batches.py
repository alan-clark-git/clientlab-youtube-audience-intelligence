#!/usr/bin/env python3
"""Read consecutive comment batches and verify the analysis ledger."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

BATCH_SIZE = 175
DISPLAY_LIMIT = 25_000
RETAINED = "REIU"
LABELS = {"R": "retained", "C": "excluded_creator", "N": "excluded_noise", "B": "excluded_beginner"}
LEGACY_LABELS = {"E": "retained_explicit", "I": "retained_inferred", "U": "retained_unstated",
                 "M": "excluded_mismatch"}
AUDIT_LABELS = LABELS | LEGACY_LABELS
PREFERENCE_FILE = Path(__file__).resolve().parents[1] / "filtering-preference.json"


class AuditError(Exception):
    pass


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def manifest_for(run):
    manifest = read_json(run / "manifest.json")
    if manifest.get("schema") != 1 or manifest.get("status") not in {"complete", "partial", "failed"}:
        raise AuditError("The collection manifest is missing a final status. Finish collection first.")
    return manifest


def records_for(run):
    directory = run / "batch-notes"
    records = sorted(directory.glob("batch-*.json"))
    for number, path in enumerate(records, 1):
        if path.name != f"batch-{number:08d}.json":
            raise AuditError("Batch notes have a missing or unexpected batch number.")
    return records


def batch_from(dataset, number, start, offset):
    rows = []
    displayed = 0
    with dataset.open("rb") as source:
        source.seek(offset)
        end_offset = offset
        while len(rows) < BATCH_SIZE:
            line = source.readline()
            if not line:
                break
            original = json.loads(line)
            row = {
                "row": start + len(rows), "video": original["video_id"],
                "is_creator": original["is_creator"], "is_reply": original["is_reply"],
                "likes": original["likes"], "text": original["text"],
            }
            size = len(json.dumps(row, ensure_ascii=False))
            if rows and displayed + size > DISPLAY_LIMIT:
                break
            displayed += size
            rows.append(row)
            end_offset = source.tell()
    return {"batch": number, "start": start, "next_row": start + len(rows),
            "start_offset": offset, "next_offset": end_offset, "rows": rows}


def next_batch(run):
    records = records_for(run)
    if records:
        last = read_json(records[-1])
        start, offset = last["next_row"], last["next_offset"]
    else:
        start, offset = 1, 0
    return batch_from(run / "comments.jsonl", len(records) + 1, start, offset)


def record_labels():
    selected = read_json(PREFERENCE_FILE) if PREFERENCE_FILE.exists() else "A"
    if selected == "A":
        return "RCN"
    if selected == "B":
        return "RCNB"
    raise AuditError("The saved filtering preference must be A or B.")


def order_grouped_labels(groups, batch, allowed_labels):
    creator_flags = {row["row"]: row["is_creator"] is True for row in batch["rows"]}
    assigned = {}
    for label, rows in groups.items():
        if label == "C" or label not in allowed_labels or not isinstance(rows, list):
            raise AuditError("Group non-creator row numbers in lists under the allowed audience labels.")
        for number in rows:
            if type(number) is not int or number not in creator_flags:
                raise AuditError("Each row number must be an integer within this batch.")
            if creator_flags[number]:
                raise AuditError(f"Row {number} is a confirmed creator. The script assigns C automatically.")
            if number in assigned:
                raise AuditError(f"Row {number} has more than one label.")
            assigned[number] = label
    missing = [number for number, creator in creator_flags.items() if not creator and number not in assigned]
    if missing:
        raise AuditError(f"Missing labels for rows: {', '.join(map(str, missing))}.")
    return "".join("C" if creator else assigned[number] for number, creator in creator_flags.items())


def validate_note(note, batch, allowed_labels):
    if not isinstance(note, dict) or set(note) != {"batch", "labels", "observations", "quotes"}:
        raise AuditError("Provide batch, labels, observations and quotes in the batch note.")
    if type(note["batch"]) is not int or note["batch"] != batch["batch"] or not batch["rows"]:
        raise AuditError("The note must describe the next nonempty batch.")
    labels = note["labels"]
    if isinstance(labels, dict):
        labels = order_grouped_labels(labels, batch, allowed_labels)
    if not isinstance(labels, str) or len(labels) != len(batch["rows"]) or set(labels).difference(allowed_labels):
        raise AuditError(f"Write exactly one {'/'.join(allowed_labels)} label for each batch row, in order.")
    for row, label in zip(batch["rows"], labels):
        if (row["is_creator"] is True) != (label == "C"):
            raise AuditError(f"Creator exclusion disagrees with the verified creator flag at row {row['row']}.")
    if not isinstance(note["observations"], str) or not note["observations"].strip():
        raise AuditError("Write a batch observation. State when the batch contained no eligible evidence.")
    if not isinstance(note["quotes"], list):
        raise AuditError("Quotes must be a list.")
    checked = set()
    for quote in note["quotes"]:
        if not isinstance(quote, dict) or set(quote) != {"row", "text"}:
            raise AuditError("Each quote needs its row number and exact text.")
        row, phrase = quote["row"], quote["text"]
        if type(row) is not int or not batch["start"] <= row < batch["next_row"]:
            raise AuditError("Quote row is outside this batch.")
        index = row - batch["start"]
        if (
            labels[index] not in RETAINED or not isinstance(phrase, str) or "\n" in phrase
            or not 3 <= len(phrase.split()) <= 8 or phrase not in batch["rows"][index]["text"]
        ):
            raise AuditError(f"Quote for row {row} must use 3–8 exact, consecutive words from a retained row.")
        if phrase in checked:
            raise AuditError("Record each excerpt once per batch.")
        checked.add(phrase)
    return labels


def record_batch(run, note):
    batch = next_batch(run)
    labels = validate_note(note, batch, record_labels())
    directory = run / "batch-notes"
    directory.mkdir(exist_ok=True)
    record = {key: value for key, value in batch.items() if key != "rows"} | note | {"labels": labels}
    target = directory / f"batch-{batch['batch']:08d}.json"
    with target.open("x", encoding="utf-8") as output:
        json.dump(record, output, ensure_ascii=False, indent=2)
        output.write("\n")


def audit(run, manifest, brief=None):
    dataset = run / "comments.jsonl"
    with dataset.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != manifest["dataset_sha256"]:
        raise AuditError("The dataset no longer matches the collection manifest.")
    counts = dict.fromkeys(AUDIT_LABELS, 0)
    verified_quotes = set()
    start, offset = 1, 0
    records = records_for(run)
    for number, path in enumerate(records, 1):
        record = read_json(path)
        batch = batch_from(dataset, number, start, offset)
        for key in ("start", "next_row", "start_offset", "next_offset"):
            if record.get(key) != batch[key]:
                raise AuditError(f"Dataset coverage disagrees with batch {number}.")
        labels = validate_note({key: record[key] for key in ("batch", "labels", "observations", "quotes")},
                               batch, AUDIT_LABELS)
        verified_quotes.update(quote["text"] for quote in record["quotes"])
        for label in labels:
            counts[label] += 1
        start, offset = batch["next_row"], batch["next_offset"]
    if dataset.stat().st_size != offset or manifest["comments"] != start - 1:
        raise AuditError("The batch notes do not cover every collected comment. Continue with the next batch.")
    retained = sum(counts[label] for label in RETAINED)
    breakdown = {name: counts[label] for label, name in AUDIT_LABELS.items() if label in LABELS or counts[label]}
    summary = {"batches": len(records), "processed": start - 1, "retained": retained,
               "excluded": start - 1 - retained, "breakdown": breakdown}
    if brief:
        summary["brief_words"] = verify_brief(brief, summary, manifest, verified_quotes)
    return summary


def verify_brief(path, summary, manifest, verified_quotes):
    content = path.read_text(encoding="utf-8")
    headings = re.findall(r"^### (.+)$", content, re.M)
    expected = ["Filter Check", "5–6 Core Audience Truths", "The Single Biggest Takeaway"]
    if headings != expected:
        raise AuditError("Use the three brief headings from the installed skill, in order.")
    words = len(content.split())
    if words >= 600:
        raise AuditError(f"The brief has {words} words. Keep it under 600.")
    totals = re.search(r"^Total comments: (\d+) \| [^\n]+?: (\d+) \(", content, re.M)
    if not totals or tuple(map(int, totals.groups())) != (summary["processed"], summary["retained"]):
        raise AuditError("The Filter Check counts disagree with the batch records.")
    if manifest["status"] != "complete" and "Coverage: " not in content:
        raise AuditError("Include a Coverage line for incomplete collection.")
    if any(phrase not in verified_quotes for phrase in re.findall("“([^”\n]+)”", content)):
        raise AuditError("Every quoted phrase in the brief must match a verified batch excerpt.")
    return words


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("next", help="Read the next unrecorded batch.")
    record = commands.add_parser("record", help="Validate and save batch notes.")
    record.add_argument("--file", type=Path, required=True)
    check = commands.add_parser("audit", help="Verify complete coverage and optionally the final brief.")
    check.add_argument("--brief", type=Path)
    args = parser.parse_args()
    try:
        manifest = manifest_for(args.run)
        if args.action == "next":
            batch = next_batch(args.run)
            print(json.dumps({key: value for key, value in batch.items() if key != "rows"}))
            for row in batch["rows"]:
                print(json.dumps(row, ensure_ascii=False))
        elif args.action == "record":
            record_batch(args.run, read_json(args.file))
        else:
            print(json.dumps(audit(args.run, manifest, args.brief), indent=2))
    except (AuditError, OSError, ValueError, KeyError) as error:
        print(f"Batch error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
