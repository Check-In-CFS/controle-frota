import re
import xml.etree.ElementTree as ET
from defusedxml.ElementTree import fromstring as fromstring_seguro
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File

from app.auth_deps import exigir_admin, exigir_operacional, obter_usuario_atual, UsuarioLogado
from app.auditoria import registrar_log
from app.database import get_supabase
from app import consulta_cnpj, fotos_notas, leitura_nota
from app.rate_limit import limitar_por_chave
from app.maquina_guard import validar_maquina_permite_lancamento
from app.estoque import mover_saldo, produto_por_nome, registrar_movimento
from app.schemas.produtos import EntradaMercadoria
from app.schemas.notas_fiscais import NotaFiscal, NotaFiscalCreate, NotaFiscalUpdate

router = APIRouter(prefix="/notas-fiscais", tags=["Notas Fiscais"])

SELECT_COM_JOIN = (
    "*, fornecedores(nome), notas_fiscais_maquinas(maquinas(codigo)), notas_fiscais_itens(*)"
)

# Namespace padrão dos XMLs de NF-e emitidos pela SEFAZ
NFE_NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}


def _achatar(registro: dict) -> dict:
    fornecedor = registro.pop("fornecedores", None) or {}
    vinculos = registro.pop("notas_fiscais_maquinas", None) or []
    registro["fornecedor_nome"] = fornecedor.get("nome")
    registro["maquinas"] = [
        v["maquinas"]["codigo"] for v in vinculos if v.get("maquinas")
    ]
    registro["itens"] = registro.pop("notas_fiscais_itens", None) or []
    return registro


def _garantir_sem_entrada(sb, nota_id: int) -> None:
    """Itens que já deram entrada no estoque não podem ser trocados nem apagados (o saldo ficaria errado)."""
    ja_entrou = sb.table("notas_fiscais_itens").select("id, quantidade_recebida").eq("nota_fiscal_id", nota_id).execute()
    if any(float(i.get("quantidade_recebida") or 0) > 0 for i in ja_entrou.data):
        raise HTTPException(
            status_code=409,
            detail="Esta nota já teve entrada de mercadoria no estoque. Ajuste o estoque pelo produto em vez de alterar a nota.",
        )


def _chave_itens(itens) -> list:
    """Itens comparáveis sem olhar id/ordem (o formulário de edição sempre reenvia a lista inteira)."""
    def campo(i, nome):
        return i[nome] if isinstance(i, dict) else getattr(i, nome)
    return sorted((campo(i, "nome").strip(), float(campo(i, "quantidade")), float(campo(i, "valor_unitario"))) for i in itens)


def _validar_maquinas_dos_itens(itens: list, maquinas_da_nota: list[int]) -> None:
    """Um item só pode ir para uma máquina que está vinculada à própria nota."""
    permitidas = set(maquinas_da_nota or [])
    for item in itens:
        if item.maquina_id is not None and item.maquina_id not in permitidas:
            raise HTTPException(status_code=422, detail=f"O item '{item.nome}' está numa máquina que não foi vinculada a esta nota.")


def _sincronizar_maquinas_dos_itens(sb, atuais: list, novos: list) -> None:
    """Mesmos itens, só a máquina de algum mudou: atualiza no lugar (mantém o vínculo com o estoque)."""
    def chave(i):
        return _chave_itens([i])[0]
    for atual, novo in zip(sorted(atuais, key=chave), sorted(novos, key=chave)):
        if atual.get("maquina_id") != novo.maquina_id:
            sb.table("notas_fiscais_itens").update({"maquina_id": novo.maquina_id}).eq("id", atual["id"]).execute()


def _substituir_itens(sb, nota_id: int, itens: list) -> None:
    atuais = sb.table("notas_fiscais_itens").select("*").eq("nota_fiscal_id", nota_id).execute().data
    if _chave_itens(atuais) == _chave_itens(itens):
        # os itens são os mesmos (o formulário reenvia tudo): no máximo mudou a máquina de algum
        _sincronizar_maquinas_dos_itens(sb, atuais, itens)
        return
    _garantir_sem_entrada(sb, nota_id)
    sb.table("notas_fiscais_itens").delete().eq("nota_fiscal_id", nota_id).execute()
    if itens:
        linhas = [
            {
                "nota_fiscal_id": nota_id,
                "nome": item.nome,
                "quantidade": item.quantidade,
                "valor_unitario": item.valor_unitario,
                # só manda a coluna quando o item tem máquina
                **({"maquina_id": item.maquina_id} if item.maquina_id is not None else {}),
            }
            for item in itens
        ]
        sb.table("notas_fiscais_itens").insert(linhas).execute()


@router.get("", response_model=list[NotaFiscal])
def listar_notas_fiscais(
    tipo: Optional[str] = None,
    maquina_id: Optional[int] = None,
    centro_despesa_id: Optional[int] = None,
    fornecedor_id: Optional[int] = None,
    data_inicio: Optional[date] = None,
    data_fim: Optional[date] = None,
    busca: Optional[str] = None,
):
    """Filtros equivalentes à tela: Pesquisar, Tipo, Máquina, Fornecedor, Centro de Despesa, Período de/até."""
    sb = get_supabase()

    if maquina_id:
        # filtra pelas notas vinculadas a essa máquina específica via tabela de junção
        vinculos = sb.table("notas_fiscais_maquinas").select("nota_fiscal_id").eq("maquina_id", maquina_id).execute()
        ids = [v["nota_fiscal_id"] for v in vinculos.data]
        if not ids:
            return []
        query = sb.table("notas_fiscais").select(SELECT_COM_JOIN).in_("id", ids)
    else:
        query = sb.table("notas_fiscais").select(SELECT_COM_JOIN)

    if tipo:
        query = query.eq("tipo", tipo)
    if centro_despesa_id:
        query = query.eq("centro_despesa_id", centro_despesa_id)
    if fornecedor_id:
        query = query.eq("fornecedor_id", fornecedor_id)
    if data_inicio:
        query = query.gte("data_emissao", data_inicio.isoformat())
    if data_fim:
        query = query.lte("data_emissao", data_fim.isoformat())
    if busca:
        query = query.ilike("numero", f"%{busca}%")

    resp = query.order("data_emissao", desc=True).execute()
    return [_achatar(r) for r in resp.data]


def _validar_referencias(sb, nota) -> None:
    """Confirma que fornecedor/centro de despesa informados realmente existem,
    dando uma mensagem específica em vez de deixar o banco recusar sem contexto."""
    fornecedor_id = getattr(nota, "fornecedor_id", None)
    if fornecedor_id is not None:
        existe = sb.table("fornecedores").select("id").eq("id", fornecedor_id).execute()
        if not existe.data:
            raise HTTPException(status_code=422, detail="Fornecedor selecionado não existe. Escolha outro ou cadastre um novo.")

    centro_despesa_id = getattr(nota, "centro_despesa_id", None)
    if centro_despesa_id is not None:
        existe = sb.table("centros_despesa").select("id").eq("id", centro_despesa_id).execute()
        if not existe.data:
            raise HTTPException(status_code=422, detail="Centro de despesa selecionado não existe.")


@router.post("", response_model=NotaFiscal, status_code=201)
def criar_nota_fiscal(nota: NotaFiscalCreate, usuario: UsuarioLogado = Depends(exigir_operacional)):
    sb = get_supabase()

    # Mecânico só pode anexar foto que ele mesmo enviou (o caminho começa com o id dele)
    if nota.arquivo_url and usuario.papel != "admin" and not fotos_notas.caminho_do_usuario(usuario, nota.arquivo_url):
        raise HTTPException(status_code=403, detail="Foto inválida para esta nota.")

    _validar_referencias(sb, nota)

    for maquina_id in (nota.maquina_ids or []):
        validar_maquina_permite_lancamento(maquina_id)
    _validar_maquinas_dos_itens(nota.itens, nota.maquina_ids)

    dados = nota.model_dump(mode="json", exclude={"maquina_ids", "itens"})
    resp = sb.table("notas_fiscais").insert(dados).execute()
    nota_id = resp.data[0]["id"]

    if nota.maquina_ids:
        vinculos = [{"nota_fiscal_id": nota_id, "maquina_id": mid} for mid in nota.maquina_ids]
        sb.table("notas_fiscais_maquinas").insert(vinculos).execute()

    if nota.itens:
        _substituir_itens(sb, nota_id, nota.itens)

    criada = sb.table("notas_fiscais").select(SELECT_COM_JOIN).eq("id", nota_id).execute()
    achatada = _achatar(criada.data[0])
    registrar_log(usuario, "criar", "nota_fiscal", nota_id, f"Nota fiscal {achatada['numero']}/{achatada['serie']} cadastrada", dados_depois=resp.data[0])
    return achatada


@router.patch("/{nota_id}", response_model=NotaFiscal)
def atualizar_nota_fiscal(nota_id: int, nota: NotaFiscalUpdate, usuario: UsuarioLogado = Depends(exigir_admin)):
    sb = get_supabase()

    existente = sb.table("notas_fiscais").select("*").eq("id", nota_id).execute()
    if not existente.data:
        raise HTTPException(status_code=404, detail="Nota fiscal não encontrada")
    antes = existente.data[0]

    _validar_referencias(sb, nota)

    dados = nota.model_dump(mode="json", exclude_unset=True, exclude={"maquina_ids", "itens"})

    if nota.maquina_ids is not None:
        for maquina_id in nota.maquina_ids:
            validar_maquina_permite_lancamento(maquina_id)

    dados_depois_tabela = antes
    if dados:
        resp = sb.table("notas_fiscais").update(dados).eq("id", nota_id).execute()
        if not resp.data:
            raise HTTPException(status_code=404, detail="Nota fiscal não encontrada")
        dados_depois_tabela = resp.data[0]

    if nota.itens is not None:
        if nota.maquina_ids is not None:
            maquinas_finais = nota.maquina_ids
        else:
            vinc = sb.table("notas_fiscais_maquinas").select("maquina_id").eq("nota_fiscal_id", nota_id).execute().data
            maquinas_finais = [v["maquina_id"] for v in vinc]
        _validar_maquinas_dos_itens(nota.itens, maquinas_finais)

    if nota.maquina_ids is not None:
        # substitui os vínculos: apaga os antigos e recria com a lista nova
        sb.table("notas_fiscais_maquinas").delete().eq("nota_fiscal_id", nota_id).execute()
        if nota.maquina_ids:
            vinculos = [{"nota_fiscal_id": nota_id, "maquina_id": mid} for mid in nota.maquina_ids]
            sb.table("notas_fiscais_maquinas").insert(vinculos).execute()
        if nota.itens is None:
            # tirou uma máquina da nota sem mexer nos itens: os itens dela voltam a ser "divididos"
            itens_atuais = sb.table("notas_fiscais_itens").select("*").eq("nota_fiscal_id", nota_id).execute().data
            for item in itens_atuais:
                if item.get("maquina_id") is not None and item["maquina_id"] not in nota.maquina_ids:
                    sb.table("notas_fiscais_itens").update({"maquina_id": None}).eq("id", item["id"]).execute()

    if nota.itens is not None:
        _substituir_itens(sb, nota_id, nota.itens)

    atualizada = sb.table("notas_fiscais").select(SELECT_COM_JOIN).eq("id", nota_id).execute()
    if not atualizada.data:
        raise HTTPException(status_code=404, detail="Nota fiscal não encontrada")
    numero_serie = f"{antes['numero']}/{antes['serie']}"
    registrar_log(usuario, "atualizar", "nota_fiscal", nota_id, f"Nota fiscal {numero_serie} atualizada", dados_antes=antes, dados_depois=dados_depois_tabela)
    return _achatar(atualizada.data[0])


@router.delete("/{nota_id}", status_code=204)
def excluir_nota_fiscal(nota_id: int, usuario: UsuarioLogado = Depends(exigir_admin)):
    sb = get_supabase()
    _garantir_sem_entrada(sb, nota_id)
    existente = sb.table("notas_fiscais").select("*").eq("id", nota_id).execute()
    resp = sb.table("notas_fiscais").delete().eq("id", nota_id).execute()
    if not resp.data:
        raise HTTPException(status_code=404, detail="Nota fiscal não encontrada")
    # notas_fiscais_maquinas e notas_fiscais_itens são apagadas em cascata pela FK ON DELETE CASCADE
    numero_serie = f"{existente.data[0]['numero']}/{existente.data[0]['serie']}" if existente.data else f"id={nota_id}"
    registrar_log(usuario, "excluir", "nota_fiscal", nota_id, f"Nota fiscal {numero_serie} excluída", dados_antes=(existente.data[0] if existente.data else None))


@router.post("/{nota_id}/entrada-mercadoria", response_model=NotaFiscal)
def dar_entrada_de_mercadoria(nota_id: int, dados: EntradaMercadoria, usuario: UsuarioLogado = Depends(exigir_operacional)):
    """
    Marca que a mercadoria da nota chegou: cada item vira saldo de um produto do catálogo
    (existente ou criado agora) e fica no estoque aguardando a retirada. Pode ser parcial.
    """
    sb = get_supabase()
    nota = sb.table("notas_fiscais").select("*").eq("id", nota_id).execute()
    if not nota.data:
        raise HTTPException(status_code=404, detail="Nota fiscal não encontrada")

    itens_da_nota = {
        i["id"]: i
        for i in sb.table("notas_fiscais_itens").select("*").eq("nota_fiscal_id", nota_id).execute().data
    }

    # valida tudo antes de mexer em qualquer saldo
    ja_visto = set()
    for entrada in dados.itens:
        item = itens_da_nota.get(entrada.item_id)
        if item is None:
            raise HTTPException(status_code=422, detail=f"O item {entrada.item_id} não pertence a esta nota.")
        if entrada.item_id in ja_visto:
            raise HTTPException(status_code=422, detail="Item repetido na entrada.")
        ja_visto.add(entrada.item_id)
        pendente = float(item["quantidade"]) - float(item.get("quantidade_recebida") or 0)
        if entrada.quantidade > pendente + 1e-9:
            raise HTTPException(status_code=422, detail=f"'{item['nome']}': só falta dar entrada de {pendente:g}.")
        if not entrada.produto_id and not entrada.novo_produto and not item.get("produto_id"):
            raise HTTPException(status_code=422, detail=f"'{item['nome']}': escolha um produto do estoque ou crie um novo.")

    for entrada in dados.itens:
        item = itens_da_nota[entrada.item_id]
        produto_id = entrada.produto_id or item.get("produto_id")
        if entrada.novo_produto and not entrada.produto_id:
            existente = produto_por_nome(sb, item["nome"])
            if existente:
                produto_id = existente["id"]
            else:
                produto_id = sb.table("produtos").insert({"nome": item["nome"]}).execute().data[0]["id"]
        elif not sb.table("produtos").select("id").eq("id", produto_id).execute().data:
            raise HTTPException(status_code=422, detail=f"Produto do item '{item['nome']}' não encontrado.")

        mover_saldo(sb, produto_id, entrada.quantidade)
        registrar_movimento(
            sb, usuario, produto_id, "entrada", entrada.quantidade,
            nota_fiscal_id=nota_id, nota_item_id=item["id"], observacao=dados.observacao,
        )
        sb.table("notas_fiscais_itens").update({
            "produto_id": produto_id,
            "quantidade_recebida": float(item.get("quantidade_recebida") or 0) + entrada.quantidade,
        }).eq("id", item["id"]).execute()

    registrar_log(usuario, "entrada_mercadoria", "nota_fiscal", nota_id,
                  f"Entrada de mercadoria da nota {nota.data[0]['numero']}/{nota.data[0]['serie']} ({len(dados.itens)} item(ns))")
    atualizada = sb.table("notas_fiscais").select(SELECT_COM_JOIN).eq("id", nota_id).execute()
    return _achatar(atualizada.data[0])


# ==================== Importação de XML (NF-e) ====================

def _texto(elemento: Optional[ET.Element]) -> Optional[str]:
    return elemento.text.strip() if elemento is not None and elemento.text else None


def _extrair_nfe(xml_bytes: bytes) -> dict:
    """
    Extrai os campos relevantes de um XML de NF-e padrão SEFAZ.
    Lança HTTPException(422) com mensagem específica se o XML não for reconhecido.
    """
    try:
        root = fromstring_seguro(xml_bytes)
    except ET.ParseError as exc:
        raise HTTPException(status_code=422, detail=f"Arquivo XML inválido ou corrompido: {exc}")
    except Exception as exc:
        # defusedxml lança sua própria exceção quando detecta um XML malicioso
        # (entidades expandindo demais, referências externas, etc)
        raise HTTPException(status_code=422, detail="Arquivo XML rejeitado por motivo de segurança.")

    inf_nfe = root.find(".//nfe:infNFe", NFE_NS)
    if inf_nfe is None:
        raise HTTPException(
            status_code=422,
            detail="XML não parece ser uma NF-e válida (tag <infNFe> não encontrada).",
        )

    ide = inf_nfe.find("nfe:ide", NFE_NS)
    emit = inf_nfe.find("nfe:emit", NFE_NS)
    total = inf_nfe.find(".//nfe:ICMSTot", NFE_NS)

    if ide is None or emit is None or total is None:
        raise HTTPException(
            status_code=422,
            detail="XML de NF-e incompleto: faltam informações obrigatórias (identificação, emitente ou totais).",
        )

    numero = _texto(ide.find("nfe:nNF", NFE_NS))
    serie = _texto(ide.find("nfe:serie", NFE_NS)) or "1"
    data_emissao_raw = _texto(ide.find("nfe:dhEmi", NFE_NS)) or _texto(ide.find("nfe:dEmi", NFE_NS))

    if not numero or not data_emissao_raw:
        raise HTTPException(
            status_code=422,
            detail="XML de NF-e sem número da nota ou data de emissão -- não é possível importar.",
        )

    data_emissao = data_emissao_raw[:10]  # "2026-08-20T10:00:00-03:00" -> "2026-08-20"

    cnpj_emit = _texto(emit.find("nfe:CNPJ", NFE_NS))
    nome_emit = _texto(emit.find("nfe:xNome", NFE_NS))
    if not cnpj_emit:
        raise HTTPException(status_code=422, detail="XML de NF-e sem CNPJ do emitente -- não é possível vincular o fornecedor.")
    cnpj_emit = re.sub(r"\D", "", cnpj_emit)

    valor_total_raw = _texto(total.find("nfe:vNF", NFE_NS))
    valor_total = float(valor_total_raw) if valor_total_raw else 0.0

    itens = []
    for det in inf_nfe.findall("nfe:det", NFE_NS):
        prod = det.find("nfe:prod", NFE_NS)
        if prod is None:
            continue
        nome_item = _texto(prod.find("nfe:xProd", NFE_NS)) or "Item sem descrição"
        qtd_raw = _texto(prod.find("nfe:qCom", NFE_NS))
        valor_unit_raw = _texto(prod.find("nfe:vUnCom", NFE_NS))
        itens.append({
            "nome": nome_item[:200],
            "quantidade": float(qtd_raw) if qtd_raw else 1.0,
            "valor_unitario": float(valor_unit_raw) if valor_unit_raw else 0.0,
        })

    return {
        "numero": numero[-10:],  # numero da NF-e pode ter mais de 10 dígitos em raras exceções; trunca com segurança
        "serie": serie,
        "data_emissao": data_emissao,
        "valor_total": valor_total,
        "fornecedor_cnpj": cnpj_emit,
        "fornecedor_nome": nome_emit,
        "itens": itens,
    }


@router.post("/importar-xml")
def importar_xml_nfe(arquivo: UploadFile = File(...), usuario: UsuarioLogado = Depends(exigir_operacional)):
    """
    Lê um XML de NF-e e devolve os campos já preenchidos (número, série, data,
    valor total, itens e fornecedor) para revisão antes de salvar. Se o
    fornecedor (por CNPJ) ainda não existir no cadastro, ele é criado
    automaticamente com os dados básicos do emitente.
    """
    if not arquivo.filename.lower().endswith(".xml"):
        raise HTTPException(status_code=422, detail="Envie um arquivo .xml de NF-e.")

    TAMANHO_MAXIMO = 2 * 1024 * 1024  # 2MB -- uma NF-e real tem no máximo algumas centenas de KB
    conteudo = arquivo.file.read(TAMANHO_MAXIMO + 1)
    if len(conteudo) > TAMANHO_MAXIMO:
        raise HTTPException(status_code=413, detail="Arquivo XML muito grande (máximo 2MB).")

    dados = _extrair_nfe(conteudo)

    sb = get_supabase()
    cnpj = dados.pop("fornecedor_cnpj")
    nome_emit = dados.pop("fornecedor_nome")

    fornecedor_resp = sb.table("fornecedores").select("id, nome").eq("cnpj", cnpj).execute()
    if fornecedor_resp.data:
        fornecedor = fornecedor_resp.data[0]
    else:
        novo = sb.table("fornecedores").insert({
            "nome": nome_emit or f"Fornecedor {cnpj}",
            "cnpj": cnpj,
        }).execute()
        fornecedor = novo.data[0]
        registrar_log(usuario, "criar", "fornecedor", fornecedor["id"], f"Fornecedor {fornecedor['nome']} criado automaticamente via importação de XML de NF-e")

    dados["fornecedor_id"] = fornecedor["id"]
    dados["fornecedor_nome"] = fornecedor["nome"]
    return dados


LEITURAS_POR_HORA = 30


def _cadastrar_fornecedor_da_foto(sb, usuario: UsuarioLogado, dados: dict) -> None:
    """
    Fornecedor lido da foto e ainda não cadastrado: cadastra na hora. O nome vem da consulta pública
    do CNPJ; se a consulta falhar, entra como "Fornecedor <CNPJ>" (nome provisório, o admin corrige).
    O CNPJ só chega aqui se passou na conferência do dígito verificador.
    """
    cnpj = dados["fornecedor_cnpj"]
    try:
        empresa = consulta_cnpj.buscar_empresa(cnpj)
        novo = sb.table("fornecedores").insert({
            "nome": empresa["nome"] if empresa else f"Fornecedor {cnpj}",
            "cnpj": cnpj,
            "telefone": empresa["telefone"] if empresa else None,
            "email": empresa["email"] if empresa else None,
        }).execute().data[0]
    except Exception as exc:  # nunca derruba o envio da foto
        print(f"[notas_fiscais] não foi possível cadastrar o fornecedor {cnpj}: {exc}")
        return
    dados["fornecedor_id"] = novo["id"]
    dados["fornecedor_nome"] = novo["nome"]
    dados["fornecedor_cadastrado"] = True
    dados["fornecedor_nome_provisorio"] = empresa is None
    detalhe = "pela consulta do CNPJ" if empresa else "com nome provisório (consulta do CNPJ indisponível)"
    registrar_log(usuario, "criar", "fornecedor", novo["id"], f"Fornecedor {novo['nome']} cadastrado automaticamente a partir da foto de uma nota, {detalhe}", dados_depois=novo)


@router.post("/ler-foto")
def ler_foto_nota(arquivo: UploadFile = File(...), usuario: UsuarioLogado = Depends(exigir_operacional)):
    """
    Recebe a foto da nota, guarda no Storage (bucket privado) e tenta ler os dados com IA.
    Devolve o caminho da foto (para gravar na nota) e os campos lidos como SUGESTÃO --
    quem lança confere antes de salvar. Se a leitura falhar, a foto fica guardada do mesmo jeito.
    """
    limitar_por_chave(
        f"foto:{usuario.id}", LEITURAS_POR_HORA, 3600,
        "Muitas fotos enviadas em pouco tempo. Aguarde um pouco e tente de novo.",
    )

    conteudo = arquivo.file.read(fotos_notas.TAMANHO_MAXIMO_UPLOAD + 1)
    if len(conteudo) > fotos_notas.TAMANHO_MAXIMO_UPLOAD:
        raise HTTPException(status_code=413, detail="Foto muito grande (máximo 12MB).")

    jpeg = fotos_notas.normalizar_imagem(conteudo)
    sb = get_supabase()
    caminho = fotos_notas.guardar_foto(sb, usuario, jpeg)

    dados, aviso = None, None
    if not leitura_nota.disponivel():
        aviso = "A leitura automática não está disponível agora. A foto foi guardada; preencha os dados manualmente."
    else:
        try:
            dados = leitura_nota.saneado(leitura_nota.ler_nota(jpeg))
        except Exception as exc:
            print(f"[notas_fiscais] falha na leitura da foto: {exc}")
            aviso = "Não consegui ler a foto. Ela foi guardada; preencha os dados manualmente."

    if dados:
        dados["fornecedor_id"] = None
        dados["fornecedor_cadastrado"] = False
        dados["fornecedor_nome_provisorio"] = False
        if dados["fornecedor_cnpj"]:
            # casa o emitente com um fornecedor já cadastrado (pelo CNPJ); se não houver, cadastra
            achou = sb.table("fornecedores").select("id, nome").eq("cnpj", dados["fornecedor_cnpj"]).execute()
            if achou.data:
                dados["fornecedor_id"] = achou.data[0]["id"]
                dados["fornecedor_nome"] = achou.data[0]["nome"]
            else:
                _cadastrar_fornecedor_da_foto(sb, usuario, dados)
        registrar_log(usuario, "criar", "nota_fiscal", None, "Foto de nota fiscal enviada e lida")

    return {"arquivo_url": caminho, "dados": dados, "aviso": aviso}


@router.get("/{nota_id}/foto")
def foto_da_nota(nota_id: int, usuario: UsuarioLogado = Depends(obter_usuario_atual)):
    """Link temporário (2 min) da foto. Só admin e quem enviou a foto podem abrir."""
    sb = get_supabase()
    resp = sb.table("notas_fiscais").select("arquivo_url").eq("id", nota_id).execute()
    if not resp.data or not resp.data[0].get("arquivo_url"):
        raise HTTPException(status_code=404, detail="Esta nota não tem foto.")

    caminho = resp.data[0]["arquivo_url"]
    if not fotos_notas.usuario_pode_ver(usuario, caminho):
        raise HTTPException(status_code=403, detail="Você não tem permissão para ver esta foto.")

    if caminho.startswith(("http://", "https://")):  # notas antigas, com link externo
        return {"url": caminho}
    return {"url": fotos_notas.link_temporario(sb, caminho)}
