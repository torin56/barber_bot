from dataclasses import dataclass
from datetime import time

WORKING_HOURS_START = time(9, 0)
WORKING_HOURS_END = time(20, 0)
SLOT_MINUTES = 30
MAX_BOOKING_DAYS_AHEAD = 14


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    price: int
    duration_minutes: int


SERVICES: list[Service] = [
    Service("haircut", "Мужская стрижка", 800, 30),
    Service("beard", "Стрижка бороды", 500, 20),
    Service("combo", "Стрижка + борода", 1200, 50),
    Service("kids", "Детская стрижка", 600, 25),
    Service("styling", "Укладка", 700, 30),
]

SERVICE_BY_ID = {service.id: service for service in SERVICES}
