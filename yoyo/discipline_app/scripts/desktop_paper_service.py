"""Install the Mac practice worker without changing any other Spike agent or ledger."""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys

LABEL = 'com.spike.desktop.paper'
ROOT = Path(__file__).resolve().parents[3]
RUNTIME = Path.home() / 'Library/Application Support/SpikeDesktop/Paper'
PYTHON = Path.home() / 'Library/Caches/SpikeDiscipline/service-venv/bin/python'
PLIST = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('install', 'start', 'stop', 'status'))
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('This helper is macOS only.')
    domain = f'gui/{os.getuid()}'
    target = f'{domain}/{LABEL}'
    status = subprocess.run(['launchctl', 'print', target], text=True, capture_output=True)
    if args.command == 'status':
        print(LABEL, 'not loaded' if status.returncode else 'loaded')
        for line in status.stdout.splitlines():
            if line.strip().startswith(('pid = ', 'state = ', 'last exit code = ')):
                print(line.strip())
        return status.returncode
    if args.command == 'stop':
        return subprocess.call(['launchctl', 'bootout', target])
    if not PYTHON.exists():
        parser.error('Install the isolated Spike service runtime first.')
    os.umask(0o077)
    if args.command == 'install':
        RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
        document = dict(Label=LABEL, ProgramArguments=[str(PYTHON), '-m', 'yoyo.discipline_app.desktop_paper_api'],
                        WorkingDirectory=str(ROOT), RunAtLoad=True, KeepAlive=True,
                        ThrottleInterval=15, ProcessType='Background',
                        StandardOutPath=str(RUNTIME / 'service.stdout.log'),
                        StandardErrorPath=str(RUNTIME / 'service.stderr.log'))
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        if PLIST.exists():
            if plistlib.loads(PLIST.read_bytes()) != document:
                parser.error('A different agent already uses the practice label.')
        else:
            with PLIST.open('xb') as output:
                plistlib.dump(document, output)
    if not PLIST.exists():
        parser.error('Install the desktop practice worker first.')
    if status.returncode:
        subprocess.run(['launchctl', 'bootstrap', domain, str(PLIST)], check=True)
    print('Desktop practice worker loaded. Only public prices and the private paper ledger are used.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
