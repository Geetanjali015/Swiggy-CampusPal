from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.deps import user_from_token
from app.db.session import SessionLocal
from app.models import Squad
from app.services.events import hub, squad_room, user_room
from app.services.squads import active_member

router = APIRouter()


@router.websocket("/ws")
async def websocket(ws: WebSocket, token: str, squad_id: int | None = None):
    """Authenticated socket. Joins the user's own room and, if a member, the squad room.
    Messages are invalidation hints only - data is always refetched over REST."""
    db = SessionLocal()
    try:
        user = user_from_token(db, token)
        if user is None:
            await ws.close(code=4401)
            return
        rooms = [user_room(user.id)]
        if squad_id is not None:
            squad = db.get(Squad, squad_id)
            if squad is None or active_member(squad, user.id) is None:
                await ws.close(code=4403)
                return
            rooms.append(squad_room(squad_id))
    finally:
        db.close()
    await ws.accept()
    for r in rooms:
        await hub.join(r, ws)
    try:
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    finally:
        for r in rooms:
            hub.leave(r, ws)
