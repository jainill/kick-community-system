
from getpass import getpass

from sqlalchemy.exc import SQLAlchemyError

from backend.app.database.connection import SessionLocal
from backend.app.models.streamer import Streamer
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.services.password_service import hash_password


def main():
    db = SessionLocal()

    try:
        streamers = db.query(Streamer).order_by(Streamer.id).all()

        if not streamers:
            print("No streamers exist yet. Create a streamer first.")
            return

        print("\nStreamer Owner Setup")
        print("--------------------")

        for streamer in streamers:
            print(
                f"ID: {streamer.id} | "
                f"Name: {streamer.name} | "
                f"Slug: {streamer.slug}"
            )

        slug = input("\nEnter the streamer slug: ").strip().lower()

        streamer = (
            db.query(Streamer)
            .filter(Streamer.slug == slug)
            .first()
        )

        if not streamer:
            print("Streamer not found.")
            return

        existing_owner = (
            db.query(DashboardAccount)
            .filter(
                DashboardAccount.streamer_id == streamer.id,
                DashboardAccount.role == "owner",
            )
            .first()
        )

        if existing_owner:
            print("This streamer already has an Owner account.")
            print("No account was created.")
            return

        username = input("Choose the Owner username: ").strip().lower()

        if not username or len(username) > 100:
            print("Username must contain between 1 and 100 characters.")
            return

        if any(character.isspace() for character in username):
            print("Username cannot contain spaces.")
            return

        existing_username = (
            db.query(DashboardAccount)
            .filter(
                DashboardAccount.streamer_id == streamer.id,
                DashboardAccount.username == username,
            )
            .first()
        )

        if existing_username:
            print("That username is already used by this streamer.")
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

        account = DashboardAccount(
            streamer_id=streamer.id,
            username=username,
            password_hash=password_hash,
            role="owner",
            is_active=True,
        )

        db.add(account)
        db.commit()

        print("\nStreamer Owner account created successfully.")
        print(f"Streamer: {streamer.name}")
        print(f"Username: {username}")

    except SQLAlchemyError:
        db.rollback()
        print("Database error. The account was not created.")

    finally:
        db.close()


if __name__ == "__main__":
    main()
