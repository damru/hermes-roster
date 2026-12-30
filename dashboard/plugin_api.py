"""The routes of the Roster tab, under /api/plugins/roster/: the page itself and one bridge to its API."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'src'))

from fastapi import APIRouter
from pydantic import BaseModel

from hermes_roster import store
from hermes_roster.api import Api

router = APIRouter()
api = Api(store.default_weights())


class Call(BaseModel):
    method: str
    path: str
    body: dict | None = None


@router.get('/page')
def page():
    """The page, which the desktop half renders in a sandboxed frame."""
    return {'html': (ROOT/'src'/'hermes_roster'/'roster.html').read_text(encoding='utf-8')}


@router.post('/call')
def call(req: Call):
    """One request of the page to `Api.handle`; its status travels in the reply, so the page shows the error text itself."""
    status, body = api.handle(req.method, req.path, req.body)
    return {'status': status, 'body': body}
