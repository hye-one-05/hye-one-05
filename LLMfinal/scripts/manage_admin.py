"""Grant/revoke admin on an existing local account. Never creates a password."""
import argparse,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import accounts


def main():
    parser=argparse.ArgumentParser();parser.add_argument('username');parser.add_argument('--revoke',action='store_true');args=parser.parse_args()
    with accounts.database() as db:
        row=db.execute('SELECT id FROM users WHERE username=?',(args.username.strip().casefold(),)).fetchone()
        if not row:raise SystemExit('Existing local account not found. Register on the welcome screen first.')
        if args.revoke:
            count=db.execute("SELECT COUNT(*) FROM account_controls WHERE role='admin' AND disabled=0 AND user_id<>?",(row['id'],)).fetchone()[0]
            if count<1:raise SystemExit('Keep at least one active administrator.')
        db.execute('INSERT OR REPLACE INTO account_controls VALUES (?,?,0)',(row['id'],'user' if args.revoke else 'admin'))
    print('Local account role updated. Sign in again to refresh the menu.')


if __name__=='__main__':main()
