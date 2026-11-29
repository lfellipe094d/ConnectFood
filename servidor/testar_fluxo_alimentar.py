"""Teste rápido local da cadeia cardápio -> ficha técnica -> pedido -> consumo de estoque.
Execute em ambiente de teste: python testar_fluxo_alimentar.py
"""
import os, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="connectfood-test-"))
from fastapi.testclient import TestClient
import main

client = TestClient(main.app)
created = client.post("/api/v1/usuarios", json={"nome":"Admin Teste","usuario":"admin_teste","senha":"SenhaTeste123!","role":"ADMIN"})
assert created.status_code == 201, created.text
login = client.post("/api/v1/auth/login", data={"username":"admin_teste","password":"SenhaTeste123!"})
assert login.status_code == 200, login.text
headers = {"Authorization": "Bearer " + login.json()["access_token"]}
cat = client.post("/api/v1/categorias", json={"nome":"Lanches"}, headers=headers)
assert cat.status_code == 201, cat.text
prod = client.post("/api/v1/produtos", json={"nome":"Hambúrguer teste","categoria_id":cat.json()["id"],"preco":25}, headers=headers)
assert prod.status_code == 201, prod.text
ing = client.post("/api/v1/ingredientes", json={"nome":"Carne","unidade":"g","estoque":1000,"estoque_minimo":100}, headers=headers)
assert ing.status_code == 201, ing.text
recipe = client.put(f"/api/v1/produtos/{prod.json()['id']}/ficha-tecnica", json=[{"ingrediente_id":ing.json()["id"],"quantidade":150}], headers=headers)
assert recipe.status_code == 200, recipe.text
order = client.post("/api/v1/pedidos", json={"origem":"BALCAO","cliente":"Teste","itens":[{"produto_id":prod.json()["id"],"quantidade":2}]}, headers=headers)
assert order.status_code == 201, order.text
status = client.patch(f"/api/v1/pedidos/{order.json()['id']}/status", json={"status":"CONFIRMADO"}, headers=headers)
assert status.status_code == 200, status.text
stock = client.get("/api/v1/ingredientes", headers=headers).json()[0]["estoque"]
assert stock == 700, stock
print("OK: autenticação, cardápio, ficha técnica, pedido e baixa de ingredientes.")
