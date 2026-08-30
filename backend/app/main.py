from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import animals, health_reports, herds, official, profiles, reference, vet_cases

settings = get_settings()

app = FastAPI(title="Livestock Health Surveillance API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(profiles.router)
app.include_router(reference.router)
app.include_router(health_reports.router)
app.include_router(animals.router)
app.include_router(herds.router)
app.include_router(vet_cases.router)
app.include_router(official.router)


@app.get("/health")
async def health_check():
    return {"status": "ok"}
