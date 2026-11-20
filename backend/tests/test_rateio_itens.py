import pytest

from app.routers.financeiro import ratear_nota
from tests.conftest import cabecalho


def soma(partes):
    return round(sum(v for _, v in partes), 2)


def test_sem_itens_divide_igual():
    assert dict(ratear_nota(300, [1, 2, 3], [])) == {1: 100, 2: 100, 3: 100}


def test_item_com_maquina_vai_inteiro_para_ela():
    # farol de 300 só da máquina 2; nota de 300 com 3 máquinas
    partes = dict(ratear_nota(300, [1, 2, 3], [{"quantidade": 1, "valor_unitario": 300, "maquina_id": 2}]))
    assert partes == {1: 0, 2: 300, 3: 0}


def test_um_item_para_cada_maquina():
    itens = [
        {"quantidade": 1, "valor_unitario": 100, "maquina_id": 1},
        {"quantidade": 2, "valor_unitario": 50, "maquina_id": 2},
        {"quantidade": 1, "valor_unitario": 250, "maquina_id": 3},
    ]
    assert dict(ratear_nota(450, [1, 2, 3], itens)) == {1: 100, 2: 100, 3: 250}


def test_frete_e_itens_sem_maquina_dividem_igual():
    # 2 itens com máquina (200 + 100), 1 item sem máquina (60) e 30 de frete -> sobra 90 dividido por 3
    itens = [
        {"quantidade": 1, "valor_unitario": 200, "maquina_id": 1},
        {"quantidade": 1, "valor_unitario": 100, "maquina_id": 2},
        {"quantidade": 1, "valor_unitario": 60, "maquina_id": None},
    ]
    partes = dict(ratear_nota(390, [1, 2, 3], itens))
    assert partes == {1: 230, 2: 130, 3: 30}
    assert soma(partes.items()) == 390


def test_item_de_maquina_que_saiu_da_nota_conta_como_dividido():
    partes = ratear_nota(300, [1, 2], [{"quantidade": 1, "valor_unitario": 300, "maquina_id": 9}])
    assert dict(partes) == {1: 150, 2: 150}


@pytest.mark.parametrize("valor,itens", [
    (100, [{"quantidade": 3, "valor_unitario": 33.33, "maquina_id": 1}]),
    (90, [{"quantidade": 1, "valor_unitario": 120, "maquina_id": 2}]),  # desconto: itens passam do total
])
def test_soma_das_partes_e_sempre_o_valor_da_nota(valor, itens):
    assert soma(ratear_nota(valor, [1, 2, 3], itens)) == valor


# ---------- API ----------

def nota_payload(**extra):
    base = {"numero": "10", "serie": "1", "fornecedor_id": 1, "data_emissao": "2026-11-10", "tipo": "peca", "valor_total": 300}
    return {**base, **extra}


def test_item_nao_pode_ir_para_maquina_fora_da_nota(client, banco):
    banco.tabelas["maquinas"] = [{"id": 1, "codigo": "A", "situacao": "ativa"}]
    banco.tabelas["fornecedores"] = [{"id": 1, "nome": "F"}]
    payload = nota_payload(maquina_ids=[1], itens=[{"nome": "Farol", "quantidade": 1, "valor_unitario": 300, "maquina_id": 2}])
    r = client.post("/notas-fiscais", json=payload, headers=cabecalho("admin"))
    assert r.status_code == 422 and "não foi vinculada" in r.json()["detail"]
    assert not [1 for t, _ in banco.inseridos if t == "notas_fiscais"]  # nada gravado


def test_item_com_maquina_da_nota_e_gravado_com_ela(client, banco):
    banco.tabelas["maquinas"] = [{"id": 1, "codigo": "A", "situacao": "ativa"}]
    banco.tabelas["fornecedores"] = [{"id": 1, "nome": "F"}]
    payload = nota_payload(maquina_ids=[1], itens=[{"nome": "Farol", "quantidade": 1, "valor_unitario": 300, "maquina_id": 1}])
    client.post("/notas-fiscais", json=payload, headers=cabecalho("admin"))
    itens = [c for c in banco.consultas if c.nome == "notas_fiscais_itens" and c._op == "insert"]
    assert itens and itens[0]._payload[0]["maquina_id"] == 1


def test_item_sem_maquina_nao_manda_a_coluna(client, banco):
    banco.tabelas["fornecedores"] = [{"id": 1, "nome": "F"}]
    client.post("/notas-fiscais", json=nota_payload(itens=[{"nome": "Óleo", "quantidade": 1, "valor_unitario": 300}]), headers=cabecalho("admin"))
    itens = [c for c in banco.consultas if c.nome == "notas_fiscais_itens" and c._op == "insert"]
    assert itens and "maquina_id" not in itens[0]._payload[0]


def test_trocar_so_a_maquina_de_um_item_recebido_nao_trava(client, banco):
    banco.tabelas["notas_fiscais"] = [{"id": 1, "numero": "10", "serie": "1", "fornecedor_id": 1, "data_emissao": "2026-11-10",
                                       "tipo": "peca", "valor_total": 300, "created_at": "2026-11-10T10:00:00Z"}]
    banco.tabelas["notas_fiscais_itens"] = [{"id": 5, "nota_fiscal_id": 1, "nome": "Farol", "quantidade": 1, "valor_unitario": 300,
                                             "quantidade_recebida": 1, "maquina_id": None}]
    banco.tabelas["notas_fiscais_maquinas"] = [{"nota_fiscal_id": 1, "maquina_id": 2}]
    r = client.patch("/notas-fiscais/1", json={"itens": [{"nome": "Farol", "quantidade": 1, "valor_unitario": 300, "maquina_id": 2}]}, headers=cabecalho("admin"))
    assert r.status_code == 200, r.text
    assert ("notas_fiscais_itens", {"maquina_id": 2}) in banco.atualizacoes
