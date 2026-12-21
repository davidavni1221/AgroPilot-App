"""The data access functions in repository.py, called directly on a real, empty database. No HTTP."""
from datetime import date

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

import repository as repo
from tables import emitters, soils

TOMATO = {"name": "Tomato", "kc_ini": 0.6, "kc_mid": 1.15, "kc_end": 0.8,
          "l_ini": 30, "l_dev": 40, "l_mid": 45, "l_late": 30, "root_depth_m": 0.7}
LOAM = {"id": "loam", "name": "Loam", "available_water_mm_per_m": 140}
DRIPPER = {"id": "drip-2", "name": "Dripper", "flow_lph": 2.3}


@pytest.fixture
def farm(session):
    """A farm, plus the crop, soil and emitter a plot must point at."""
    repo.create_crop(session, "tomato", TOMATO)
    session.execute(insert(soils).values(LOAM))
    session.execute(insert(emitters).values(DRIPPER))
    session.commit()
    return repo.create_farm(session, "North")


def plot_values(farm, **changes):
    return {"farm_id": farm["id"], "name": "Block A", "area_m2": 1000.5, "crop_id": "tomato",
            "planting_date": date(2026, 3, 1), "soil_id": "loam", "row_spacing_m": 1.2,
            "emitter_spacing_m": 0.3, "emitter_id": "drip-2", "lat": 31.25, "lon": 34.79, **changes}


# --- An empty database ---
def test_empty_database(session):
    for rows in (repo.list_crops, repo.list_soils, repo.list_emitters, repo.list_farms, repo.list_plots):
        assert rows(session) == []
    for row in (repo.get_crop, repo.get_soil, repo.get_emitter, repo.get_farm, repo.get_plot, repo.get_photo):
        assert row(session, "nope") is None


# --- Round trips: what you write is what you read back ---
def test_crop_round_trip(session):
    created = repo.create_crop(session, "tomato", TOMATO)
    assert created == {"id": "tomato", **TOMATO}
    assert repo.get_crop(session, "tomato") == created
    assert repo.list_crops(session) == [created]


def test_soil_and_emitter_round_trip(session, farm):
    assert repo.get_soil(session, "loam") == LOAM
    assert repo.list_soils(session) == [LOAM]
    assert repo.get_emitter(session, "drip-2") == DRIPPER
    assert repo.list_emitters(session) == [DRIPPER]


@pytest.mark.parametrize("name", ["North", "חוות הצפון", "O'Brien; DROP TABLE farms", "x" * 10_000])
def test_farm_round_trip(session, name):
    farm = repo.create_farm(session, name)
    assert farm["name"] == name
    assert repo.get_farm(session, farm["id"]) == farm


def test_plot_round_trip(session, farm):
    plot = repo.create_plot(session, plot_values(farm))
    # The date is stored as text, YYYY-MM-DD.
    assert plot == {"id": plot["id"], **plot_values(farm), "planting_date": "2026-03-01"}
    assert repo.get_plot(session, plot["id"]) == plot


def test_writes_are_committed(session, farm):
    plot = repo.create_plot(session, plot_values(farm))
    repo.save_photo(session, plot["id"], "k", "image/png")
    session.rollback()  # would undo anything a function forgot to commit
    assert repo.get_plot(session, plot["id"]) == plot
    assert repo.get_photo(session, plot["id"])["key"] == "k"


# --- Updates and deletes touch only their own row ---
def test_rename_farm(session, farm):
    other = repo.create_farm(session, "South")
    repo.rename_farm(session, farm["id"], "Far north")
    session.rollback()
    assert repo.get_farm(session, farm["id"])["name"] == "Far north"
    assert repo.get_farm(session, other["id"]) == other


def test_delete_farm(session, farm):
    other = repo.create_farm(session, "South")
    repo.delete_farm(session, farm["id"])
    session.rollback()
    assert repo.list_farms(session) == [other]


def test_update_plot(session, farm):
    plot = repo.create_plot(session, plot_values(farm))
    other = repo.create_plot(session, plot_values(farm, name="Block B"))
    updated = repo.update_plot(session, plot["id"], {"area_m2": 5.0, "planting_date": date(2026, 4, 2)})
    session.rollback()
    assert updated == {**plot, "area_m2": 5.0, "planting_date": "2026-04-02"}
    assert repo.get_plot(session, plot["id"]) == updated
    assert repo.get_plot(session, other["id"]) == other


def test_update_unknown_plot_returns_none(session):
    assert repo.update_plot(session, "nope", {"area_m2": 5.0}) is None


def test_delete_plot_takes_its_photo_only(session, farm):
    plot, other = (repo.create_plot(session, plot_values(farm, name=name)) for name in ("Block A", "Block B"))
    for each in (plot, other):
        repo.save_photo(session, each["id"], f"key-{each['name']}", "image/jpeg")
    repo.delete_plot(session, plot["id"])
    session.rollback()
    assert repo.list_plots(session) == [other]
    assert repo.get_photo(session, plot["id"]) is None
    assert repo.get_photo(session, other["id"])["key"] == "key-Block B"


def test_second_photo_replaces_the_first(session, farm):
    plot = repo.create_plot(session, plot_values(farm))
    repo.save_photo(session, plot["id"], "first", "image/jpeg")
    repo.save_photo(session, plot["id"], "second", "image/png")
    assert repo.get_photo(session, plot["id"]) == {"plot_id": plot["id"], "key": "second", "content_type": "image/png"}


# --- Lists and filters ---
def test_lists_are_sorted_by_id_bytewise(session):
    # Capitals before small letters on both databases, whatever the locale of the server.
    for crop_id in ("a-b", "B", "a", "a_b", "A"):
        repo.create_crop(session, crop_id, TOMATO)
    assert [crop["id"] for crop in repo.list_crops(session)] == ["A", "B", "a", "a-b", "a_b"]


def test_list_plots_of_one_farm(session, farm):
    south = repo.create_farm(session, "South")
    mine = [repo.create_plot(session, plot_values(farm, name=name)) for name in ("Block A", "Block B")]
    theirs = repo.create_plot(session, plot_values(south))  # the same name on another farm is fine
    by_id = lambda plots: sorted(plots, key=lambda plot: plot["id"])
    assert repo.list_plots(session, farm["id"]) == by_id(mine)
    assert repo.list_plots(session, south["id"]) == [theirs]
    assert repo.list_plots(session, "nope") == []
    assert repo.list_plots(session) == by_id([*mine, theirs])


def test_plot_names_are_case_sensitive(session, farm):
    upper = repo.create_plot(session, plot_values(farm, name="Block A"))
    lower = repo.create_plot(session, plot_values(farm, name="block a"))
    assert repo.get_plot_by_name(session, farm["id"], "Block A") == upper
    assert repo.get_plot_by_name(session, farm["id"], "block a") == lower
    assert repo.get_plot_by_name(session, farm["id"], "BLOCK A") is None


def test_plot_name_is_looked_up_on_one_farm(session, farm):
    south = repo.create_farm(session, "South")
    repo.create_plot(session, plot_values(farm))
    assert repo.get_plot_by_name(session, south["id"], "Block A") is None


def test_farm_totals(session, farm):
    south = repo.create_farm(session, "South")
    repo.create_plot(session, plot_values(farm, name="Block A", area_m2=1000.5))
    repo.create_plot(session, plot_values(farm, name="Block B", area_m2=500.25))
    assert repo.get_farm_totals(session, farm["id"]) == {"plot_count": 2, "total_area_m2": 1500.75}
    assert repo.get_farm_totals(session, south["id"]) == {"plot_count": 0, "total_area_m2": 0}


# --- Constraints: the database refuses, even when no handler checked first ---
@pytest.mark.parametrize("column", ["farm_id", "crop_id", "soil_id", "emitter_id"])
def test_plot_with_an_unknown_reference(session, farm, column):
    with pytest.raises(IntegrityError):
        repo.create_plot(session, plot_values(farm, **{column: "nope"}))
    session.rollback()
    assert repo.list_plots(session) == []


@pytest.mark.parametrize("column", ["farm_id", "name", "area_m2", "crop_id", "planting_date", "soil_id",
                                    "row_spacing_m", "emitter_spacing_m", "emitter_id", "lat", "lon"])
def test_plot_missing_a_required_field(session, farm, column):
    values = plot_values(farm)
    del values[column]
    with pytest.raises(IntegrityError):
        repo.create_plot(session, values)


@pytest.mark.parametrize("column", list(TOMATO))
def test_crop_missing_a_required_field(session, column):
    values = {key: value for key, value in TOMATO.items() if key != column}
    with pytest.raises(IntegrityError):
        repo.create_crop(session, "tomato", values)


def test_farm_without_a_name(session):
    with pytest.raises(IntegrityError):
        repo.create_farm(session, None)


def test_duplicate_crop_id(session):
    repo.create_crop(session, "tomato", TOMATO)
    with pytest.raises(IntegrityError):
        repo.create_crop(session, "tomato", TOMATO)


def test_duplicate_plot_name_on_the_same_farm(session, farm):
    repo.create_plot(session, plot_values(farm))
    with pytest.raises(IntegrityError):
        repo.create_plot(session, plot_values(farm))


@pytest.mark.parametrize("change", [{"name": "Block A"}, {"crop_id": "nope"}, {"area_m2": None}])
def test_update_plot_that_breaks_a_constraint(session, farm, change):
    repo.create_plot(session, plot_values(farm))
    plot = repo.create_plot(session, plot_values(farm, name="Block B"))
    with pytest.raises(IntegrityError):
        repo.update_plot(session, plot["id"], change)
    session.rollback()
    assert repo.get_plot(session, plot["id"]) == plot


def test_delete_farm_that_still_has_plots(session, farm):
    plot = repo.create_plot(session, plot_values(farm))
    with pytest.raises(IntegrityError):
        repo.delete_farm(session, farm["id"])
    session.rollback()
    assert repo.list_plots(session) == [plot]


def test_photo_of_an_unknown_plot(session):
    with pytest.raises(IntegrityError):
        repo.save_photo(session, "nope", "k", "image/png")
