"""密碼登入 → 長效 JWT；其他 API 以 Bearer Token 驗證。"""

import hmac
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import get_settings

router = APIRouter(prefix="/api", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)

# 登入失敗速率限制：單一 IP 15 分鐘內 5 次；全站 15 分鐘內 30 次（防止偽造 IP 繞過）
_WINDOW = 15 * 60
_PER_IP_LIMIT = 5
_GLOBAL_LIMIT = 30
_failures: dict[str, deque[float]] = defaultdict(deque)
_GLOBAL = "*"


class LoginIn(BaseModel):
    password: str


class LoginOut(BaseModel):
    token: str
    expires_at: datetime


def _client_ip(request: Request) -> str:
    # 經 Tailscale Funnel 進來時，最右邊的 X-Forwarded-For 才是代理附加的可信值
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _recent(key: str, now: float) -> deque[float]:
    q = _failures[key]
    while q and now - q[0] > _WINDOW:
        q.popleft()
    return q


def _check_rate_limit(ip: str) -> None:
    now = time.monotonic()
    if len(_recent(ip, now)) >= _PER_IP_LIMIT or len(_recent(_GLOBAL, now)) >= _GLOBAL_LIMIT:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "嘗試次數過多，請 15 分鐘後再試")


def _record_failure(ip: str) -> None:
    now = time.monotonic()
    _failures[ip].append(now)
    _failures[_GLOBAL].append(now)


def token_key() -> bytes:
    settings = get_settings()
    return hmac.digest(settings.signing_secret.encode(), b"owner-jwt-v2\0" + settings.app_password.encode(), "sha256")


def issue_token() -> LoginOut:
    settings = get_settings()
    now = datetime.now(UTC)
    exp = now + timedelta(days=settings.token_ttl_days)
    token = jwt.encode({"sub": "owner", "iat": now, "exp": exp}, token_key(), algorithm="HS256")
    return LoginOut(token=token, expires_at=exp)


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, request: Request) -> LoginOut:
    settings = get_settings()
    if not settings.app_password:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "伺服器尚未設定 APP_PASSWORD")
    ip = _client_ip(request)
    _check_rate_limit(ip)
    if not hmac.compare_digest(body.password.encode(), settings.app_password.encode()):
        _record_failure(ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "密碼錯誤")
    return issue_token()


def require_auth(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "請先登入")
    api_key = get_settings().api_key
    if api_key and hmac.compare_digest(credentials.credentials.encode(), api_key.encode()):
        return {"sub": "api", "exp": 4102444800}  # 固定金鑰：給程式用，不會過期
    try:
        return jwt.decode(credentials.credentials, token_key(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登入已失效，請重新登入") from None


@router.get("/me")
def me(claims: dict = Depends(require_auth)) -> dict:
    return {"ok": True, "expires_at": datetime.fromtimestamp(claims["exp"], UTC)}
