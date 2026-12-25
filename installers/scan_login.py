"""For the security scan only: signs in to a throwaway demo tracker and prints the cookies."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import auth, db  # noqa: E402

con = db.connect(Path(sys.argv[1]))
if not con.execute("SELECT 1 FROM users WHERE full_name='Meera Demo'").fetchone():
    sys.exit("Only for a demo tracker")
admin = con.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
con.execute("UPDATE users SET must_change=0 WHERE id=?", (admin,))
print(f"session_id={auth.start_session(con, admin)};device_id={'a' * 32}", end="")
