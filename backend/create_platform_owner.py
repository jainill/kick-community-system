
from getpass import getpass

from sqlalchemy.exc import SQLAlchemyError

from backend.app.database.connection import SessionLocal
from backend.app.models.platform_account import PlatformAccount
from backend.app.services.password_service import hash_password


def main():
    db = SessionLocal()

    try:
        existing_account = db.query(PlatformAccount.id).first()

        if existing_account:
            print("A Platform Owner account already exists.")
            print("No account was created.")
            return

        print("\nInitial Platform Owner Setup")
        print("----------------------------")

        username = input("Choose your username: ").strip().lower()

        if not username or len(username) > 100:
            print("Username must contain between 1 and 100 characters.")
            return

        if any(character.isspace() for character in username):
            print("Username cannot contain spaces.")
            return

        password = getpass("Choose a password (minimum 12 characters): ")
        confirmation = getpass("Confirm password: ")

        if password != confirmation:
            print("Passwords do not match.")
            return

        try:
            password_hash = hash_password(password)
        except ValueError as exc:
            print(str(exc))
            return

        account = PlatformAccount(
            username=username,
            password_hash=password_hash,
            is_active=True,
        )

        db.add(account)
        db.commit()

        print("\nPlatform Owner account created successfully.")
        print("You can now use your Platform Owner credentials to log in.")

    except SQLAlchemyError:
        db.rollback()
        print("Database error. The account was not created.")

    finally:
        db.close()


if __name__ == "__main__":
    main()
