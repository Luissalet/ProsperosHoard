"""Build both complete native clients. Fonts come with the common family theme."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prosperos_hoard import procutil


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    npm = 'npm.cmd' if sys.platform == 'win32' else 'npm'
    for folder in ('frontend', 'editing_frontend'):
        for command in ('ci', 'run'):
            args = [npm, command] + (['build'] if command == 'run' else [])
            result = procutil.run(args, cwd=ROOT / folder, timeout=600, text=True)
            print(result.stdout, flush=True)
            if result.stderr:
                print(result.stderr, file=sys.stderr, flush=True)
            result.check_returncode()


if __name__ == '__main__':
    main()
