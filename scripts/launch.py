"""Portable launcher: test, demo, preflight, or live. Never overwrite an old folder.
Run from any directory with the project's Python interpreter.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def environment(mode, directory, auto=False):
    env = dict(os.environ)
    # Demo must not inherit real-data sources or production overrides.
    if mode == 'demo':
        env = {k: v for k, v in env.items() if (not k.startswith('IFMS_') and k != 'SOCRATA_APP_TOKEN') or k == 'IFMS_CHROMIUM'}
    env.update(IFMS_DATA_DIR=str(directory), IFMS_REQUIRE_LIVE='1' if mode == 'live' else '0',
               IFMS_AUTO_REFRESH='1' if auto else '0', IFMS_DIRECTORY_ONLY='0')
    if mode=='live' and not env.get('IFMS_SCHOOL_LOCATIONS_FILE'):
        local=[directory/'source-data'/('lcgms'+ext) for ext in ('.xlsx','.csv')]
        snapshot=ROOT/'source-data'/'lcgms.csv'
        if not any(x.is_file() for x in local) and snapshot.is_file():
            env['IFMS_BUNDLED_POSTAL_FILE']=str(snapshot)
            print('Using bundled, dated LCGMS postal snapshot. Replace with current official report when updated.',flush=True)
    return env


def command(args, env):
    print('> python ' + ' '.join(map(str, args)), flush=True)
    return subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, env=env).returncode


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode', choices=['test', 'demo', 'preflight', 'live', 'education'])
    p.add_argument('--data-dir', type=Path, help='Separate directory containing release.sqlite and reviewed imports')
    p.add_argument('--port', type=int, default=None)
    p.add_argument('--browser', action='store_true', help='Include browser acceptance in test mode')
    p.add_argument('--existing-only', action='store_true', help='Start only an existing live release; never acquire or refresh data')
    p.add_argument('--refresh', action='store_true', help='Explicitly rebuild a live release after catalog preflight')
    p.add_argument('--auto-refresh', action='store_true', help='Enable scheduled publisher refresh after live verification')
    p.add_argument('--cross-check', action='store_true', help='Recheck live publisher totals before serving an existing release')
    p.add_argument('--years-back', type=int, choices=range(1, 9), default=4)
    p.add_argument('--education-year', type=int, default=2025, choices=range(2023,2027), help='SQR report year, second academic year')
    p.add_argument('--education-csv', type=Path, help='Official SQR long-format CSV override')
    p.add_argument('--education-mapping', type=Path, help='Reviewed SQR code/label mapping')
    p.add_argument('--official-class-size', action='store_true', help='Also download June 2024–25 school class-size detail')
    p.add_argument('--class-size-file', type=Path, help='June 2024–25 class-size detail file')
    a = p.parse_args(argv)
    if a.existing_only and (a.mode!='live' or a.refresh or a.auto_refresh):p.error('--existing-only requires live mode without --refresh or --auto-refresh')
    if a.mode == 'test':
        env = environment('demo', ROOT / 'demo-data')
        rc = command(['-m', 'pytest', '-v'], env)
        if rc: return rc
        return command(['scripts/run_acceptance.py'] + (['--browser'] if a.browser else []), env)
    mode = 'demo' if a.mode == 'demo' else 'live'
    directory = (a.data_dir or ROOT / (mode + '-data')).resolve()
    if a.port is not None and not 1 <= a.port <= 65535: p.error('Port must be between 1 and 65535')
    env = environment(mode, directory)
    if a.mode == 'education':
        args=['-m','ifms.education_sync','--year',a.education_year]
        for flag,val in (('--csv',a.education_csv),('--mapping',a.education_mapping),('--class-size-file',a.class_size_file)):
            if val:args.extend([flag,val.resolve()])
        if a.official_class_size:args.append('--official-class-size')
        return command(args,env)
    if a.mode == 'preflight':
        return command(['scripts/check_catalog.py', '--output', ROOT / 'catalog-preflight.json'], env)
    if mode == 'demo':
        rc = command(['-m', 'ifms.ingest', '--demo'], env)
        if rc: return rc
    else:
        if a.existing_only and not (directory / 'release.sqlite').is_file():
            print('No existing release.sqlite in '+str(directory)+'; no data acquisition attempted.',flush=True)
            return 1
        if a.refresh or not (directory / 'release.sqlite').is_file():
            rc = command(['scripts/check_catalog.py', '--output', ROOT / 'catalog-preflight.json'], env)
            if rc:
                print('Catalog preflight failed. Existing release unchanged. Inspect catalog-preflight.json before retrying.')
                return rc
            rc = command(['-m', 'ifms.ingest', '--years-back', a.years_back], env)
            if rc: return rc
            a.cross_check = True
        args = ['-m', 'ifms.verify', '--require-live', '--output', ROOT / 'live-evidence.json']
        if a.cross_check: args.append('--cross-check')
        rc = command(args, env)
        if rc:
            print('Live acceptance failed. Existing database is preserved. See live-evidence.json. For a deficient catalog, run preflight then live --refresh.')
            return rc
        env = environment('live', directory, a.auto_refresh)
    port = a.port or (8001 if mode == 'demo' else 8000)
    print(f'Open http://127.0.0.1:{port} ({mode} mode). Press Ctrl+C to stop.', flush=True)
    try:
        return command(['-m', 'uvicorn', 'ifms.app:app', '--host', '127.0.0.1', '--port', port], env)
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
