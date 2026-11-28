import getpass
from app import create_app, db
from app.models import User

app = create_app()
with app.app_context():
    print("Existing users:", [(u.email, u.role) for u in User.query.all()])
    email = input("Email to reset: ").strip().lower()
    u = User.query.filter_by(email=email).first()
    if not u:
        print("No user with that email.")
    else:
        pw = getpass.getpass("New password (min 8 chars, letters + numbers): ")
        u.set_password(pw)
        db.session.commit()
        print("Password updated. You can log in now.")