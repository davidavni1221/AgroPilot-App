"""Data access: every query on the registry tables. No HTTP here; the handlers in main.py decide what a missing row means.

Writes commit before they return. Rows come back as dicts, and a missing row is None.
"""
import uuid
from datetime import date

from sqlalchemy import Connection, delete, func, insert, select, update

from tables import crops, emitters, farms, plot_photos, plots, soils


def _one(db: Connection, statement) -> dict | None:
    row = db.execute(statement).mappings().first()
    return None if row is None else dict(row)


def _all(db: Connection, statement) -> list[dict]:
    return [dict(row) for row in db.execute(statement).mappings()]


def _plot_values(values: dict) -> dict:
    # planting_date is stored as YYYY-MM-DD text.
    return {key: value.isoformat() if isinstance(value, date) else value for key, value in values.items()}


# --- Crops ---
def create_crop(db: Connection, id: str, values: dict) -> dict:
    db.execute(insert(crops).values(id=id, **values))
    db.commit()
    return get_crop(db, id)


def list_crops(db: Connection) -> list[dict]:
    return _all(db, select(crops).order_by(crops.c.id))


def get_crop(db: Connection, id: str) -> dict | None:
    return _one(db, select(crops).where(crops.c.id == id))


# --- Soils ---
def list_soils(db: Connection) -> list[dict]:
    return _all(db, select(soils).order_by(soils.c.id))


def get_soil(db: Connection, id: str) -> dict | None:
    return _one(db, select(soils).where(soils.c.id == id))


# --- Emitters ---
def list_emitters(db: Connection) -> list[dict]:
    return _all(db, select(emitters).order_by(emitters.c.id))


def get_emitter(db: Connection, id: str) -> dict | None:
    return _one(db, select(emitters).where(emitters.c.id == id))


# --- Farms ---
def create_farm(db: Connection, name: str) -> dict:
    farm_id = str(uuid.uuid4())
    db.execute(insert(farms).values(id=farm_id, name=name))
    db.commit()
    return {"id": farm_id, "name": name}


def list_farms(db: Connection) -> list[dict]:
    return _all(db, select(farms).order_by(farms.c.id))


def get_farm(db: Connection, id: str) -> dict | None:
    return _one(db, select(farms).where(farms.c.id == id))


def get_farm_totals(db: Connection, id: str) -> dict:
    """plot_count and total_area_m2 of the farm's plots; both 0 when it has none."""
    return _one(db, select(
        func.count(plots.c.id).label("plot_count"),
        func.coalesce(func.sum(plots.c.area_m2), 0).label("total_area_m2"),
    ).where(plots.c.farm_id == id))


def rename_farm(db: Connection, id: str, name: str) -> None:
    db.execute(update(farms).where(farms.c.id == id).values(name=name))
    db.commit()


def delete_farm(db: Connection, id: str) -> None:
    db.execute(delete(farms).where(farms.c.id == id))
    db.commit()


# --- Plots ---
def create_plot(db: Connection, values: dict) -> dict:
    plot_id = str(uuid.uuid4())
    db.execute(insert(plots).values(id=plot_id, **_plot_values(values)))
    db.commit()
    return get_plot(db, plot_id)


def list_plots(db: Connection, farm_id: str | None = None) -> list[dict]:
    statement = select(plots).order_by(plots.c.id)
    if farm_id:
        statement = statement.where(plots.c.farm_id == farm_id)
    return _all(db, statement)


def get_plot(db: Connection, id: str) -> dict | None:
    return _one(db, select(plots).where(plots.c.id == id))


def get_plot_by_name(db: Connection, farm_id: str, name: str) -> dict | None:
    return _one(db, select(plots).where(plots.c.farm_id == farm_id, plots.c.name == name))


def update_plot(db: Connection, id: str, values: dict) -> dict | None:
    db.execute(update(plots).where(plots.c.id == id).values(**_plot_values(values)))
    db.commit()
    return get_plot(db, id)


def delete_plot(db: Connection, id: str) -> None:
    # The photo row points at the plot, so it goes first. The S3 object stays.
    db.execute(delete(plot_photos).where(plot_photos.c.plot_id == id))
    db.execute(delete(plots).where(plots.c.id == id))
    db.commit()


# --- Plot photos ---
def get_photo(db: Connection, plot_id: str) -> dict | None:
    return _one(db, select(plot_photos).where(plot_photos.c.plot_id == plot_id))


def save_photo(db: Connection, plot_id: str, key: str, content_type: str) -> None:
    """One photo per plot: a second one replaces the first."""
    values = {"key": key, "content_type": content_type}
    if get_photo(db, plot_id):
        db.execute(update(plot_photos).where(plot_photos.c.plot_id == plot_id).values(**values))
    else:
        db.execute(insert(plot_photos).values(plot_id=plot_id, **values))
    db.commit()
