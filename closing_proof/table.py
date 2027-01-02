"""table.py <file>: the table of the lines of measure.py."""
import json, statistics, sys
rows = [json.loads(line[line.index("{"):]) for line in open(sys.argv[1], encoding="utf-8") if '"tree"' in line]
ms = lambda values: f"{statistics.median(values):.1f} / {max(values):.1f}"
print("| Case | Rounds of each | close() on main, median / worst | close() on the head | the medians, head - main | the cleanup alone |")
print("| --- | --- | --- | --- | --- | --- |")
for case in dict.fromkeys(["the folder empty", "2000 files, none to delete", "2000 files, 1 to delete", "2000 files, 20 to delete", "2000 files, 1 to delete, held", "2000 files, 20 to delete, held"]):
    main, head = ([r["close"] for r in rows if r["case"] == case and r["tree"] == t] for t in ("main", "head"))
    alone = [r["cleanup"] for r in rows if r["case"] == case and r["tree"] == "head"]
    if main and head:
        print(f"| {case} | {len(main)}, {len(head)} | {ms(main)} ms | {ms(head)} ms | {statistics.median(head) - statistics.median(main):+.1f} ms | {ms(alone)} ms |")
