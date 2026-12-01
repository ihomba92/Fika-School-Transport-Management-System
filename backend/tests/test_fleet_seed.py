"""The sample buses and drivers added by `pipenv run seed`."""

from app.cli import seed_sample_accounts, seed_sample_fleet
from app.extensions import db
from app.models import Bus, DriverProfile, Role, User


def test_adds_the_eight_sample_buses_and_their_drivers_once(app):
    seed_sample_accounts()
    assert seed_sample_fleet() == (8, 8)
    assert seed_sample_fleet() == (0, 0)

    assert db.session.get(Bus, "bus-03").to_dict() == {
        "id": "bus-03",
        "number": "Bus 03",
        "plate": "KDA 482K",
        "seats": 40,
    }
    peter = db.session.scalar(db.select(User).where(User.email == "driver@example.com"))
    assert peter.driver_profile.licence == "DL-0482-2019"
    assert db.session.scalar(db.select(db.func.count()).select_from(DriverProfile)) == 8
    mary = db.session.scalar(db.select(User).where(User.email == "mary.achieng@example.com"))
    assert mary.role == Role.DRIVER
    assert mary.check_password("Fika2026!")
