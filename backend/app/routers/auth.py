from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth_deps import UsuarioLogado, obter_usuario_atual
from app.auth_utils import criar_token, hash_senha, verificar_senha
from app.database import get_supabase
from app.rate_limit import limitar_login

router = APIRouter(prefix="/auth", tags=["Autenticação"])

_HASH_FALSO = None


def _hash_falso() -> str:
    global _HASH_FALSO
    if _HASH_FALSO is None:
        _HASH_FALSO = hash_senha("senha-que-ninguem-usa")
    return _HASH_FALSO


MAX_TENTATIVAS = 5
BLOQUEIO_MINUTOS = 15


class LoginPayload(BaseModel):
    usuario: str
    senha: str
    lembrar: bool = False  # "manter conectado neste aparelho"


class LoginResponse(BaseModel):
    token: str
    usuario: str
    nome: str
    papel: str


@router.post("/login", response_model=LoginResponse, dependencies=[Depends(limitar_login)])
def login(payload: LoginPayload):
    sb = get_supabase()
    resp = sb.table("usuarios").select("*").eq("usuario", payload.usuario).eq("ativo", True).execute()

    if not resp.data:
        # Gasta o mesmo tempo de uma senha errada: sem isso, a demora (bcrypt) revela se o usuário existe
        verificar_senha(payload.senha, _hash_falso())
        # Mesma mensagem genérica de sempre -- não revela se o usuário existe ou não
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")

    usuario_db = resp.data[0]

    # Bloqueio por excesso de tentativas (proteção contra força bruta)
    bloqueado_ate = usuario_db.get("bloqueado_ate")
    if bloqueado_ate:
        expira = datetime.fromisoformat(bloqueado_ate.replace("Z", "+00:00"))
        if expira > datetime.now(timezone.utc):
            minutos_restantes = max(1, int((expira - datetime.now(timezone.utc)).total_seconds() // 60) + 1)
            raise HTTPException(
                status_code=429,
                detail=f"Conta temporariamente bloqueada por excesso de tentativas. Tente novamente em {minutos_restantes} minuto(s).",
            )

    if not verificar_senha(payload.senha, usuario_db["senha_hash"]):
        tentativas = usuario_db.get("tentativas_falhas", 0) + 1
        atualizacao = {"tentativas_falhas": tentativas}
        if tentativas >= MAX_TENTATIVAS:
            atualizacao["bloqueado_ate"] = (datetime.now(timezone.utc) + timedelta(minutes=BLOQUEIO_MINUTOS)).isoformat()
            atualizacao["tentativas_falhas"] = 0
        sb.table("usuarios").update(atualizacao).eq("id", usuario_db["id"]).execute()
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")

    # Login certo -- zera qualquer contagem de tentativas anterior
    if usuario_db.get("tentativas_falhas", 0) > 0 or usuario_db.get("bloqueado_ate"):
        sb.table("usuarios").update({"tentativas_falhas": 0, "bloqueado_ate": None}).eq("id", usuario_db["id"]).execute()

    token = criar_token(usuario_db["id"], usuario_db["usuario"], usuario_db["papel"], lembrar=payload.lembrar)
    return LoginResponse(
        token=token,
        usuario=usuario_db["usuario"],
        nome=usuario_db["nome"],
        papel=usuario_db["papel"],
    )


class RenovarResponse(BaseModel):
    token: str


@router.post("/renovar", response_model=RenovarResponse)
def renovar_sessao(usuario: UsuarioLogado = Depends(obter_usuario_atual)):
    """
    Troca um token válido por um novo, com o prazo cheio de novo (sessão deslizante).
    Só para sessões "manter conectado": a sessão comum do computador continua expirando em 12 h.
    O usuário já foi conferido no banco (ativo, papel atual) pela dependency.
    """
    if not usuario.lembrar:
        raise HTTPException(status_code=403, detail="Esta sessão não é renovável. Entre novamente.")
    return RenovarResponse(token=criar_token(usuario.id, usuario.usuario, usuario.papel, lembrar=True))


class MeResponse(BaseModel):
    id: int
    usuario: str
    papel: str


@router.get("/me", response_model=MeResponse)
def me(usuario: UsuarioLogado = Depends(obter_usuario_atual)):
    """Confirma se o token ainda é válido e devolve os dados do usuário logado."""
    return MeResponse(id=usuario.id, usuario=usuario.usuario, papel=usuario.papel)
