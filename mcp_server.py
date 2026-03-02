from mcp.server.fastmcp import FastMCP
from pathlib import Path
from pydantic import BaseModel, field_validator, model_validator
from datetime import datetime
from enum import Enum
import json
import logging
from threading import Lock
import uuid


logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


BASE_DIR = Path(__file__).parent
DB_FILE = BASE_DIR / "booking_db.json"
db_lock = Lock()


class RoomEnum(str, Enum):
    Room1 = "Room1"
    Room2 = "Room2"
    Room3 = "Room3"
    Room4 = "Room4"
    Room5 = "Room5"
    Room6 = "Room6"
    Room7 = "Room7"
    Room8 = "Room8"
    Room9 = "Room9"
    Room10 = "Room10"


def load_room_db():
    if not DB_FILE.exists():
        DB_FILE.write_text("{}")

    try:
        with open(DB_FILE, "r") as f:
            content = f.read().strip()
            if not content:
                return {}
            return json.loads(content)
    except json.JSONDecodeError:
        DB_FILE.write_text("{}")
        return {}


def save_room_db(data):
    temp_file = DB_FILE.with_suffix(".tmp")
    with open(temp_file, "w") as f:
        json.dump(data, f, indent=4)
    temp_file.replace(DB_FILE)


def parse_time(time_str: str) -> datetime:
    return datetime.strptime(time_str, "%Y-%m-%d %H:%M")


def check_time_conflict(start1: str, end1: str, start2: str, end2: str) -> bool:
    s1 = parse_time(start1)
    e1 = parse_time(end1)
    s2 = parse_time(start2)
    e2 = parse_time(end2)
    return s1 < e2 and e1 > s2


class BookingRequest(BaseModel):
    username: str
    room_number: RoomEnum
    start_time: str
    end_time: str

    @field_validator('start_time', 'end_time')
    @classmethod
    def validate_time_format(cls, v):
        parse_time(v)
        return v

    # FIX 1: Use model_validator instead of field_validator for cross-field validation
    # field_validator with cross-field checks via info.data is unreliable in Pydantic v2
    # when the dependent field may have failed validation.
    @model_validator(mode='after')
    def validate_end_after_start(self):
        if self.start_time and self.end_time:
            start = parse_time(self.start_time)
            end = parse_time(self.end_time)
            if end <= start:
                raise ValueError("end_time must be after start_time")
        return self


class CancelRequest(BaseModel):
    username: str
    room_number: RoomEnum
    booking_id: str


class AvailabilityRequest(BaseModel):
    room_number: RoomEnum
    start_time: str
    end_time: str

    @field_validator('start_time', 'end_time')
    @classmethod
    def validate_time_format(cls, v):
        parse_time(v)
        return v


class AvailableRoomsRequest(BaseModel):
    start_time: str
    end_time: str

    @field_validator('start_time', 'end_time')
    @classmethod
    def validate_time_format(cls, v):
        parse_time(v)
        return v


class AvailableRoomsResponse(BaseModel):
    available_rooms: list[str]
    total_available: int


class BookingInfo(BaseModel):
    booking_id: str
    username: str
    start_time: str
    end_time: str


class StatusResponse(BaseModel):
    status: str
    message: str | None = None
    booking_id: str | None = None
    conflicting_bookings: list[BookingInfo] | None = None


# FIX 2: Removed stateless_http=True — it conflicts with streamable-http transport.
# stateless_http is only valid for the plain "http" transport in FastMCP.
mcp = FastMCP(
    "Meeting Room Booking Server",
    json_response=True
)


@mcp.tool()
def check_availability(request: AvailabilityRequest) -> StatusResponse:
    """Check if a specific room is available for a given time range. Returns availability status and any conflicting bookings."""
    # FIX 3: Hold the lock for the entire read + conflict-check operation,
    # consistent with book_room and cancel_room, preventing a TOCTOU race condition.
    with db_lock:
        data = load_room_db()

        room = request.room_number.value
        room_bookings = data.get(room, [])

        conflicts = []
        for booking in room_bookings:
            if check_time_conflict(
                request.start_time,
                request.end_time,
                booking["start_time"],
                booking["end_time"]
            ):
                conflicts.append(BookingInfo(**booking))

    if conflicts:
        return StatusResponse(
            status="unavailable",
            message=f"Room has {len(conflicts)} conflicting booking(s)",
            conflicting_bookings=conflicts
        )

    return StatusResponse(
        status="available",
        message="Room is available for the requested time"
    )


@mcp.tool()
def book_room(request: BookingRequest) -> StatusResponse:
    """Book a specific room for a given time range on behalf of a user. Returns a unique booking ID on success, or a conflict error if the room is already reserved."""
    with db_lock:
        data = load_room_db()

        room = request.room_number.value

        if room not in data:
            data[room] = []

        for booking in data[room]:
            if check_time_conflict(
                request.start_time,
                request.end_time,
                booking["start_time"],
                booking["end_time"]
            ):
                return StatusResponse(
                    status="conflict",
                    message=f"Room is already booked by {booking['username']} from {booking['start_time']} to {booking['end_time']}"
                )

        booking_id = str(uuid.uuid4())

        new_booking = {
            "booking_id": booking_id,
            "username": request.username,
            "start_time": request.start_time,
            "end_time": request.end_time
        }

        data[room].append(new_booking)
        save_room_db(data)

    return StatusResponse(
        status="success",
        message=f"Room {room} booked successfully",
        booking_id=booking_id
    )


@mcp.tool()
def cancel_room(request: CancelRequest) -> StatusResponse:
    """Cancel an existing room booking by booking ID. Only the original booking owner can cancel, and past/completed bookings cannot be cancelled."""
    with db_lock:
        data = load_room_db()

        room = request.room_number.value

        if room not in data:
            return StatusResponse(status="not_found", message="No bookings found for this room")

        room_bookings = data[room]

        booking_to_cancel = None
        for booking in room_bookings:
            if booking["booking_id"] == request.booking_id:
                booking_to_cancel = booking
                break

        if not booking_to_cancel:
            return StatusResponse(status="not_found", message="Booking ID not found")

        booking_end = parse_time(booking_to_cancel["end_time"])
        if booking_end <= datetime.now():
            return StatusResponse(
                status="expired",
                message="Cannot cancel a completed booking"
            )

        if booking_to_cancel["username"] != request.username:
            return StatusResponse(status="unauthorized", message="Only the booking owner can cancel this reservation")

        room_bookings.remove(booking_to_cancel)

        if not room_bookings:
            del data[room]

        save_room_db(data)

    return StatusResponse(
        status="cancelled",
        message=f"Booking {request.booking_id} cancelled successfully"
    )


@mcp.tool()
def list_available_rooms(request: AvailableRoomsRequest) -> AvailableRoomsResponse:
    """List all rooms that are available (no conflicts) for a given time range. Returns the room names and total count of available rooms."""
    with db_lock:
        data = load_room_db()

    available_rooms = []

    for room in RoomEnum:
        room_key = room.value
        bookings = data.get(room_key, [])

        conflict_found = False

        for booking in bookings:
            if check_time_conflict(
                request.start_time,
                request.end_time,
                booking["start_time"],
                booking["end_time"]
            ):
                conflict_found = True
                break

        if not conflict_found:
            available_rooms.append(room_key)

    return AvailableRoomsResponse(
        available_rooms=available_rooms,
        total_available=len(available_rooms)
    )


if __name__ == "__main__":
    logging.debug("Starting MCP Booking Server...")
    mcp.run(transport="streamable-http")
