"""Command-line entry point for runs and independent replay."""
import argparse
import json
import sys
from pathlib import Path

from .agent import Study, config, replay
from .planners import PlannerError, drive
from .report import render


def explain(event):
    tool = event['action']['tool']
    data = event['result']
    if tool == 'scan':
        label = data['mode'] + '  max=' + data['best']['global']
    elif tool == 'challenge':
        label = data['verdict'] + '  n=' + str(data['through_n'])
    elif tool == 'locate':
        label = 'm=%d  probes=%d' % (data['minimum_m'], len(data['trace']))
    elif tool == 'audit':
        label = 'm=' + ','.join(data)
    else:
        label = 'enumerated=%d' % data['enumerated']
    print(f"[{event['step']:02}] {tool:10} {label}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Explore two-group AUC with exact arithmetic.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--planner', choices=['local', 'bridge', 'chat'], default='local')
    modes.add_argument('--replay', type=Path, help="Recompute a JSON trace offline.")
    parser.add_argument('--target', default='0.8', help="Threshold, in (0, 0.99].")
    parser.add_argument('--n', type=int, default=10, help="Group size for control scans.")
    parser.add_argument('--band', default='0.3', help="Lower prevalence, upper = 1-band.")
    parser.add_argument('--out', type=Path, help="Directory for trace.json and index.html.")
    args = parser.parse_args()
    try:
        if args.replay:
            study = replay(json.loads(args.replay.read_text(encoding='utf-8')))
            for event in study.events:
                explain(event)
            print("Verified every action and numerical result offline.")
        else:
            study = Study(config(args.target, args.n, args.band), args.planner)
            drive(study, explain)
        out = args.out or Path('runs') / ('replay' if args.replay else args.planner)
        out.mkdir(parents=True, exist_ok=True)
        record = study.record()
        (out / 'trace.json').write_text(json.dumps(record, ensure_ascii=False, indent=2)
                                        + '\n', encoding='utf-8')
        (out / 'index.html').write_text(render(record), encoding='utf-8')
        print("Report:", out / "index.html")
    except (ValueError, OSError, PlannerError, ArithmeticError) as e:
        print("Error:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
