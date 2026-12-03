"""Read-only, aggregate-only checks of the authorized final cohort manifests."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path


def read_csv(file, required):
    reader = csv.DictReader(file)
    if not required <= set(reader.fieldnames or ()):
        raise ValueError("manifest header does not match the documented columns")
    return reader


def roster(file):
    result = {}
    for row in read_csv(file, {"participant_id", "target"}):
        key = row["participant_id"].strip()
        target = row["target"].strip()
        if not key or key in result or target not in {"0", "1"}:
            raise ValueError("roster has a missing/duplicate ID or invalid target")
        result[key] = int(target)
    return result


def verify(dev, historical, folds, excluded=None):
    if set(dev) & set(historical):
        raise ValueError("development and historical cohorts overlap")
    if Counter(dev.values()) != {0: 44, 1: 266}:
        raise ValueError("development class counts do not match the archive")
    if Counter(historical.values()) != {0: 11, 1: 69}:
        raise ValueError("historical class counts do not match the archive")

    if excluded is not None:
        ids = set()
        for row in read_csv(excluded, {"participant_id"}):
            key = row["participant_id"].strip()
            if not key or key in ids:
                raise ValueError("exclusion manifest has a missing or duplicate ID")
            ids.add(key)
        if len(ids) != 13 or ids & (set(dev) | set(historical)):
            raise ValueError("exclusion manifest count or disjointness check failed")

    seen, cell_counts, cell_classes = defaultdict(set), Counter(), defaultdict(set)
    for row in read_csv(folds, {"participant_id", "target", "repeat", "outer_fold"}):
        key, target, repeat, fold = (
            row[k].strip() for k in ("participant_id", "target", "repeat", "outer_fold")
        )
        if repeat not in {"1", "2"} or fold not in {"1", "2", "3"}:
            raise ValueError("expected two repeats of three outer development folds")
        if key not in dev or key in seen[repeat] or target != str(dev[key]):
            raise ValueError("outer folds have a duplicate, non-development ID or target mismatch")
        seen[repeat].add(key)
        cell_counts[(repeat, fold)] += 1
        cell_classes[(repeat, fold)].add(dev[key])
    if len(cell_counts) != 6 or any(seen[r] != set(dev) for r in ("1", "2")):
        raise ValueError("outer fold coverage mismatch")
    if any(value != {0, 1} for value in cell_classes.values()):
        raise ValueError("an outer fold is missing a class")
    return {
        "development": len(dev),
        "historical": len(historical),
        "outer_fold_sizes": {f"repeat_{r}_fold_{f}": n for (r, f), n in sorted(cell_counts.items())},
        "exclusions_checked": excluded is not None,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--historical", type=Path, required=True)
    parser.add_argument("--folds", type=Path, required=True)
    parser.add_argument("--excluded", type=Path)
    args = parser.parse_args(argv)
    try:
        with args.development.open(newline="", encoding="utf-8-sig") as d:
            dev = roster(d)
        with args.historical.open(newline="", encoding="utf-8-sig") as h:
            historical = roster(h)
        with args.folds.open(newline="", encoding="utf-8-sig") as f:
            if args.excluded:
                with args.excluded.open(newline="", encoding="utf-8-sig") as e:
                    result = verify(dev, historical, f, e)
            else:
                result = verify(dev, historical, f)
    except (KeyError, AttributeError, OSError, UnicodeError, csv.Error):
        parser.error("could not read a well-formed authorized CSV input")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
