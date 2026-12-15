from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CurrentUser:
    id: int
    email: str
    full_name: str
    role: str  # patient | reception | doctor
    doctor_id: int | None = None

    @property
    def first_name(self) -> str:
        return self.full_name.replace("Dr. ", "").split(" ")[0]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "first_name": self.first_name,
            "role": self.role,
            "doctor_id": self.doctor_id,
        }
