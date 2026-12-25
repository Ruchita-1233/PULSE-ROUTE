
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class PatientVitalResponse(BaseModel):
    id: int
    patient_id: int
    heart_rate: int
    spo2: float
    temperature: float
    respiratory_rate: int
    ecg_status: str
    severity: str
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PatientVitalCreate(BaseModel):
    patient_id: int
    heart_rate: int = Field(ge=20, le=250)
    spo2: float = Field(ge=0, le=100)
    temperature: float = Field(ge=25, le=45)
    respiratory_rate: int = Field(ge=1, le=80)
    ecg_status: str = "NORMAL"
