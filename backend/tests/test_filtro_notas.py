from tests.conftest import cabecalho


def test_lista_de_notas_filtra_por_fornecedor(client, banco):
    assert client.get("/notas-fiscais?fornecedor_id=7", headers=cabecalho("admin")).status_code == 200
    consulta = next(c for c in banco.consultas if c.nome == "notas_fiscais")
    assert ("eq", ("fornecedor_id", 7), {}) in consulta.chamadas
