# -*- coding: utf-8 -*-
"""Copia o bucket anexos: hatbdegzgfcppnjlqdzq (somente GET) -> tjjcjtuabdwnmdfnxfii.

Não altera tabelas nem status. Não apaga nada na origem.

Uso:
  python scripts/recuperar_storage_origem.py teste
  python scripts/recuperar_storage_origem.py copiar
  python scripts/recuperar_storage_origem.py validar
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MANIFESTO = RAIZ / "backup_migracao_supa" / "storage_manifest.json"
RELATORIO = RAIZ / "backup_migracao_supa" / "storage_recuperacao.json"
REF_ORIGEM = "hatbdegzgfcppnjlqdzq"
REF_DESTINO = "tjjcjtuabdwnmdfnxfii"
BUCKET = "anexos"


def _parse_env() -> tuple[dict[str, str], dict[str, str]]:
    active: dict[str, str] = {}
    commented: dict[str, str] = {}
    for line in (RAIZ / ".env.local").read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or "=" not in s:
            continue
        is_comment = s.startswith("#")
        if is_comment:
            s = s.lstrip("#").strip()
        if not s.startswith("SUPABASE_"):
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        v = v.strip().strip("\"'")
        if is_comment:
            commented.setdefault(k, v)
        else:
            active[k] = v
    return active, commented


def _creds() -> tuple[str, str, str, str]:
    active, commented = _parse_env()
    url_d = (active.get("SUPABASE_URL") or "").rstrip("/")
    chave_d = active.get("SUPABASE_SERVICE_ROLE_KEY") or ""
    url_o = (commented.get("SUPABASE_URL") or "").rstrip("/")
    chave_o = commented.get("SUPABASE_SERVICE_ROLE_KEY") or ""
    if REF_DESTINO not in url_d or not chave_d:
        raise SystemExit("Destino (ativo no .env.local) inválido ou sem SERVICE_ROLE_KEY.")
    if REF_ORIGEM not in url_o or not chave_o:
        raise SystemExit(
            "Origem (bloco comentado no .env.local) inválida ou sem SERVICE_ROLE_KEY."
        )
    return url_o, chave_o, url_d, chave_d


def _http(
    metodo: str,
    url: str,
    chave: str,
    corpo: bytes | None = None,
    tipo: str | None = None,
    *,
    upsert: bool = False,
    timeout: int = 180,
) -> bytes:
    req = urllib.request.Request(url, data=corpo, method=metodo)
    req.add_header("Authorization", f"Bearer {chave}")
    req.add_header("apikey", chave)
    if tipo:
        req.add_header("Content-Type", tipo)
    if upsert:
        req.add_header("x-upsert", "true")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        detalhe = exc.read()[:500]
        raise RuntimeError(f"HTTP {exc.code}: {detalhe!r}") from exc


def _objeto_url(base: str, nome: str) -> str:
    caminho = urllib.parse.quote(nome, safe="/")
    return f"{base}/storage/v1/object/{BUCKET}/{caminho}"


def _manifesto() -> list[dict]:
    if not MANIFESTO.is_file():
        raise SystemExit(f"Falta {MANIFESTO}")
    objs = json.loads(MANIFESTO.read_text(encoding="utf-8"))
    if not isinstance(objs, list) or not objs:
        raise SystemExit("Manifesto vazio.")
    return objs


def cmd_teste() -> None:
    url_o, chave_o, url_d, chave_d = _creds()
    objs = _manifesto()
    # Prefere um arquivo pequeno para o teste de egress.
    candidato = min(objs, key=lambda x: int(x.get("tamanho") or 10**12))
    nome = candidato["name"]
    tamanho = int(candidato.get("tamanho") or 0)
    mime = candidato.get("mime") or "application/octet-stream"
    print(f"Teste GET origem: {BUCKET}/{nome} ({tamanho} bytes)")
    try:
        dados = _http("GET", _objeto_url(url_o, nome), chave_o, timeout=60)
    except Exception as exc:
        print("FALHA no download da origem.")
        print(f"ERRO_EXATO: {exc}")
        if "exceed_egress_quota" in str(exc) or "402" in str(exc):
            print(
                "Ainda há bloqueio de cota/egress no projeto antigo "
                f"({REF_ORIGEM}). Liberar spend cap/plano no painel e avisar."
            )
        raise SystemExit(2)
    print(f"Download OK: {len(dados)} bytes")
    if tamanho and len(dados) != tamanho:
        raise SystemExit(f"Tamanho divergente: baixado={len(dados)} esperado={tamanho}")
    print(f"Teste POST destino: {BUCKET}/{nome}")
    _http(
        "POST",
        _objeto_url(url_d, nome),
        chave_d,
        dados,
        mime,
        upsert=True,
        timeout=60,
    )
    print("Upload no destino OK.")
    # confirma leitura no destino
    remoto = _http("GET", _objeto_url(url_d, nome), chave_d, timeout=60)
    print(f"Leitura no destino OK: {len(remoto)} bytes")
    print("TESTE_OK")


def cmd_copiar() -> None:
    url_o, chave_o, url_d, chave_d = _creds()
    objs = _manifesto()
    total = len(objs)
    copiados = pulados = falhas = 0
    erros: list[dict] = []
    print(f"Copiando {total} objeto(s) {REF_ORIGEM} -> {REF_DESTINO} (bucket {BUCKET})")
    for i, item in enumerate(objs, start=1):
        nome = item["name"]
        mime = item.get("mime") or "application/octet-stream"
        tamanho = int(item.get("tamanho") or 0)
        try:
            dados = _http("GET", _objeto_url(url_o, nome), chave_o, timeout=180)
            if tamanho and len(dados) != tamanho:
                raise RuntimeError(f"tamanho baixado {len(dados)} != {tamanho}")
            try:
                _http(
                    "POST",
                    _objeto_url(url_d, nome),
                    chave_d,
                    dados,
                    mime,
                    upsert=True,
                    timeout=180,
                )
                copiados += 1
            except Exception as exc_up:
                # já existe / conflito sem upsert efetivo
                msg = str(exc_up).lower()
                if "exist" in msg or "409" in msg:
                    pulados += 1
                else:
                    raise
        except Exception as exc:
            falhas += 1
            erros.append({"name": nome, "erro": str(exc)[:400]})
            print(f"FALHA [{i}/{total}] {nome}: {exc}")
            if "exceed_egress_quota" in str(exc) or "HTTP 402" in str(exc):
                print("Abortando: cota de egress da origem voltou a bloquear.")
                break
        if i % 25 == 0 or i == total:
            print(
                f"  progresso {i}/{total} "
                f"(copiados={copiados}, pulados={pulados}, falhas={falhas})"
            )
    rel = {
        "origem": REF_ORIGEM,
        "destino": REF_DESTINO,
        "bucket": BUCKET,
        "total_manifesto": total,
        "copiados": copiados,
        "pulados": pulados,
        "falhas": falhas,
        "erros": erros,
    }
    RELATORIO.write_text(json.dumps(rel, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Concluído: copiados={copiados} pulados={pulados} falhas={falhas} "
        f"total={total}. Relatório: {RELATORIO}"
    )
    if falhas:
        raise SystemExit(1)


def cmd_validar() -> None:
    url_o, chave_o, url_d, chave_d = _creds()
    objs = _manifesto()
    # amostra: 1 docs + 1 chat se houver
    amostras = []
    for pref in ("data/docs/", "data/chat/"):
        for item in objs:
            if str(item.get("name", "")).startswith(pref):
                amostras.append(item)
                break
    if not amostras:
        amostras = objs[:2]
    print(f"Validando {len(amostras)} amostra(s) no destino…")
    for item in amostras:
        nome = item["name"]
        tamanho = int(item.get("tamanho") or 0)
        dados = _http("GET", _objeto_url(url_d, nome), chave_d, timeout=60)
        ok = (not tamanho) or len(dados) == tamanho
        print(f"  {'OK' if ok else 'ERR'} {nome} bytes={len(dados)} esperado={tamanho}")
        if not ok:
            raise SystemExit(1)
    print("VALIDAR_OK")


COMANDOS = {
    "teste": cmd_teste,
    "copiar": cmd_copiar,
    "validar": cmd_validar,
}


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMANDOS:
        raise SystemExit(__doc__)
    COMANDOS[sys.argv[1]]()
