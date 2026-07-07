import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "bookings.db"


@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                full_name TEXT NOT NULL,
                service_id TEXT NOT NULL,
                service_name TEXT NOT NULL,
                price INTEGER NOT NULL,
                booking_date TEXT NOT NULL,
                booking_time TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(booking_date, booking_time)
            )
            """
        )


def is_slot_taken(booking_date: date, booking_time: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM bookings WHERE booking_date = ? AND booking_time = ?",
            (booking_date.isoformat(), booking_time),
        ).fetchone()
    return row is not None


def create_booking(
    *,
    user_id: int,
    username: str | None,
    full_name: str,
    service_id: str,
    service_name: str,
    price: int,
    booking_date: date,
    booking_time: str,
) -> int | None:
    with get_connection() as conn:
        try:
            cursor = conn.execute(
                """
                INSERT INTO bookings (
                    user_id, username, full_name, service_id, service_name,
                    price, booking_date, booking_time, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    username,
                    full_name,
                    service_id,
                    service_name,
                    price,
                    booking_date.isoformat(),
                    booking_time,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            return None


def get_user_bookings(user_id: int) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, service_name, price, booking_date, booking_time
            FROM bookings
            WHERE user_id = ?
            ORDER BY booking_date DESC, booking_time DESC
            """,
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]
