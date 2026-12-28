import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Security
from fastapi.responses import FileResponse
from fastapi.security import APIKeyHeader
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.config import settings
from app.database import Base, engine, get_db
from app.ingest import ingest
from app.models import Alert, AlertRule, Equipment, Reading, utcnow


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(
    title="Equipment Monitor",
    description="Collects sensor readings from HVAC equipment and raises alerts.",
    lifespan=lifespan,
)
Db = Annotated[Session, Depends(get_db)]
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(key: str | None = Security(key_header)) -> None:
    # compare_digest takes the same time for any wrong key, so timing reveals nothing.
    if key is None or not secrets.compare_digest(key.encode(), settings.api_key.encode()):
        raise HTTPException(401, "Missing or invalid API key")


Protected = [Depends(require_api_key)]


def get_equipment_or_404(equipment_id: int, db: Db) -> Equipment:
    equipment = db.get(Equipment, equipment_id)
    if equipment is None:
        raise HTTPException(404, "Equipment not found")
    return equipment


ExistingEquipment = Annotated[Equipment, Depends(get_equipment_or_404)]


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/health")
def health(db: Db) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.post(
    "/api/equipment",
    status_code=201,
    response_model=schemas.EquipmentOut,
    dependencies=Protected,
)
def create_equipment(body: schemas.EquipmentIn, db: Db):
    equipment = Equipment(**body.model_dump())
    db.add(equipment)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Equipment with this name already exists") from error
    return equipment


@app.get("/api/equipment", response_model=list[schemas.EquipmentOut])
def list_equipment(db: Db):
    return db.scalars(select(Equipment).order_by(Equipment.name)).all()


@app.delete("/api/equipment/{equipment_id}", status_code=204, dependencies=Protected)
def delete_equipment(equipment: ExistingEquipment, db: Db) -> None:
    db.delete(equipment)
    db.commit()


@app.post(
    "/api/readings",
    status_code=201,
    response_model=schemas.IngestResult,
    dependencies=Protected,
)
def add_readings(body: schemas.ReadingBatch, db: Db):
    wanted = {reading.equipment_id for reading in body.readings}
    known = set(db.scalars(select(Equipment.id).where(Equipment.id.in_(wanted))))
    if missing := sorted(wanted - known):
        raise HTTPException(404, f"Unknown equipment: {missing}")
    return ingest(db, body.readings)


@app.get("/api/equipment/{equipment_id}/readings", response_model=list[schemas.ReadingOut])
def list_readings(
    equipment: ExistingEquipment,
    db: Db,
    metric: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
):
    """Newest readings for one metric, returned oldest first so they can be charted directly."""
    newest = db.scalars(
        select(Reading)
        .where(Reading.equipment_id == equipment.id, Reading.metric == metric)
        .order_by(Reading.recorded_at.desc(), Reading.id.desc())
        .limit(limit)
    ).all()
    return newest[::-1]


@app.get("/api/equipment/{equipment_id}/summary", response_model=list[schemas.MetricSummary])
def summary(equipment: ExistingEquipment, db: Db, hours: Annotated[int, Query(ge=1, le=720)] = 24):
    rows = db.execute(
        select(
            Reading.metric,
            func.count().label("count"),
            func.min(Reading.value).label("minimum"),
            func.max(Reading.value).label("maximum"),
            func.avg(Reading.value).label("average"),
        )
        .where(
            Reading.equipment_id == equipment.id,
            Reading.recorded_at >= utcnow() - timedelta(hours=hours),
        )
        .group_by(Reading.metric)
        .order_by(Reading.metric)
    )
    return rows.mappings().all()


@app.post(
    "/api/equipment/{equipment_id}/rules",
    status_code=201,
    response_model=schemas.RuleOut,
    dependencies=Protected,
)
def create_rule(equipment: ExistingEquipment, body: schemas.RuleIn, db: Db):
    rule = AlertRule(equipment_id=equipment.id, **body.model_dump())
    db.add(rule)
    db.commit()
    return rule


@app.get("/api/equipment/{equipment_id}/rules", response_model=list[schemas.RuleOut])
def list_rules(equipment: ExistingEquipment, db: Db):
    return db.scalars(
        select(AlertRule).where(AlertRule.equipment_id == equipment.id).order_by(AlertRule.id)
    ).all()


@app.get("/api/alerts", response_model=list[schemas.AlertOut])
def list_alerts(
    db: Db,
    status: Literal["open", "resolved", "all"] = "open",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
):
    query = select(Alert).order_by(Alert.opened_at.desc(), Alert.id.desc()).limit(limit)
    if status == "open":
        query = query.where(Alert.resolved_at.is_(None))
    elif status == "resolved":
        query = query.where(Alert.resolved_at.is_not(None))
    return db.scalars(query).all()
