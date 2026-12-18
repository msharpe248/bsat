import sys
from pathlib import Path

if __name__ == "__main__":
    action, task, output = sys.argv[1:]
    if action == "measure":
        from measure import measure
        measure(task)
    elif action == "collect":
        from collect import collect
        collect(task)
    else:
        from learn import train
        train(task, Path(output))
