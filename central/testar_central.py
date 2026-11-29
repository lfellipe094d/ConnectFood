# Teste automático do Central. Rode com o .venv ativo:  python central\testar_central.py
# Usa uma pasta temporária: não mexe nos seus dados.
import os,sys,tempfile
d=tempfile.mkdtemp();os.environ.update(CENTRAL_DATA_DIR=d,CENTRAL_USUARIO="admin",CENTRAL_SENHA="senha-inicial",CENTRAL_SECRET="x"*40,GATEWAY_TOKEN="tok-gateway")
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from fastapi.testclient import TestClient
import central
with TestClient(central.app) as c:
    r=c.post("/api/login",json={"usuario":"admin","senha":"errada"});print("login errado:",r.status_code)
    r=c.post("/api/login",json={"usuario":"Admin","senha":"senha-inicial"});print("login certo:",r.status_code,r.json()["usuario"]);H={"Authorization":"Bearer "+r.json()["token"]}
    print("sem token:",c.get("/api/painel").status_code)
    r=c.post("/api/empresas",headers=H,json={"nome":"Vidros ABC","codigo":"abc","url":"http://127.0.0.1:9","valor_mensal":150,"vencimento":"2020-01-01"});e=r.json();print("criar:",r.status_code,"| chave na implantação:","CHAVE_ACESSO=cgk_" in e["implantacao"],"| CENTRAL_URL:",[l for l in e["implantacao"].splitlines() if l.startswith("CENTRAL_URL")])
    chave=[l.split("=",1)[1] for l in e["implantacao"].splitlines() if l.startswith("CHAVE_ACESSO")][0]
    print("ping com chave errada:",c.post("/api/agente/ping",json={"versao":"3.3"},headers={"X-Chave-Acesso":"cgk_errada"}).status_code)
    r=c.post("/api/agente/ping",json={"versao":"3.3","ping_ms":88,"url":"https://abc.exemplo.com"},headers={"X-Chave-Acesso":chave});print("ping com chave:",r.status_code,r.json()["status"])
    p=c.get("/api/painel",headers=H).json();i=p["empresas"][0];print("painel:",i["estado"],i["versao"],"ping agente:",i["ping_agente_ms"],"link:",i["link"],"| resumo:",p["resumo"])
    p=c.post("/api/verificar",headers=H).json();i=p["empresas"][0];print("verificar (URL inalcançável, mas agente ativo):",i["estado"],"uptime24:",i["uptime24"])
    link,priv=i["link"],i["link_privado"];print("link legível:",link,"| privado:",priv,"| tamanho da chave:",len(priv.split("/")[-1]))
    for l in (link,priv,"/ir/ABC"):
        r=c.get(l,follow_redirects=False);print(l,"->",r.status_code,r.headers.get("location"))
    print("empresa inexistente:",c.get("/ir/naoexiste").status_code,"| chave inventada:",c.get("/ir/AAAAAAAAAAAAAAAA").status_code)
    i=c.get("/api/painel",headers=H).json()["empresas"][0];print("acessos registrados:",i["acessos"])
    r=c.post("/api/empresas/1/link",headers=H);print("novo link privado:",r.status_code,r.json()["link_privado"]!=priv,"| privado antigo:",c.get(priv).status_code,"| legível continua:",c.get(link,follow_redirects=False).status_code)
    g=c.get("/api/gateway/empresa/ABC",headers={"X-Gateway-Token":"tok-gateway"});print("gateway consulta ABC:",g.status_code,g.json())
    print("gateway token errado:",c.get("/api/gateway/empresa/abc",headers={"X-Gateway-Token":"x"}).status_code,"| sem token:",c.get("/api/gateway/empresa/abc").status_code,"| inexistente:",c.get("/api/gateway/empresa/zzz",headers={"X-Gateway-Token":"tok-gateway"}).status_code)
    r=c.post("/api/empresas/1/chave",headers=H);print("nova chave:",r.status_code,r.json()["chave"]!=chave,"| chave antiga ainda vale:",c.post("/api/agente/ping",json={},headers={"X-Chave-Acesso":chave}).status_code)
    print("criar admin:",c.post("/api/admins",headers=H,json={"usuario":"maria","senha":"outra-senha-1"}).status_code,"| senha curta:",c.post("/api/admins",headers=H,json={"usuario":"jose","senha":"123"}).status_code)
    m=c.post("/api/login",json={"usuario":"maria","senha":"outra-senha-1"}).json();HM={"Authorization":"Bearer "+m["token"]}
    print("maria troca senha errada:",c.post("/api/admins/senha",headers=HM,json={"atual":"x","nova":"nova-senha-22"}).status_code,"| certa:",c.post("/api/admins/senha",headers=HM,json={"atual":"outra-senha-1","nova":"nova-senha-22"}).status_code)
    ids={a["usuario"]:a["id"] for a in c.get("/api/admins",headers=H).json()}
    print("remover a si mesmo:",c.delete(f"/api/admins/{ids['admin']}",headers=H).status_code,"| remover maria:",c.delete(f"/api/admins/{ids['maria']}",headers=H).status_code,"| token da maria depois:",c.get("/api/painel",headers=HM).status_code)
    print("eventos:",[(x["tipo"],x["mensagem"]) for x in c.get("/api/eventos",headers=H).json()][:5])
    for _ in range(5): c.post("/api/login",json={"usuario":"admin","senha":"x"})
    print("bloqueio após 5 erros:",c.post("/api/login",json={"usuario":"admin","senha":"senha-inicial"}).status_code)
