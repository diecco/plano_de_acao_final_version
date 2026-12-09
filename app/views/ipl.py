import hashlib
import json
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import flash, redirect, render_template, request, send_from_directory, session, url_for

from app.decorators import gestor_ssma_required, login_required
from app.upload_security import UploadService, UploadValidationError
from app.utils.db import get_db_connection
from app.utils.ipl_catalogo import PONTOS_IPL, PRATICAS_IPL, VERSAO_IPL


FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")
ORIGEM_IPL = "IPL"
EXTENSOES_EVIDENCIA = {"pdf", "png", "jpg", "jpeg", "xlsx"}
MAX_EVIDENCIA = 15 * 1024 * 1024


def _resolver_periodo(periodo, inicio="", fim=""):
    hoje = datetime.now(FUSO_BRASILIA).date()
    if periodo == "personalizado":
        try:
            a, b = date.fromisoformat(inicio), date.fromisoformat(fim)
            return (b, a) if a > b else (a, b)
        except (TypeError, ValueError):
            periodo = "trimestre_atual"
    deslocamento = {"trimestre_anterior": -1, "trimestre_atual": 0, "trimestre_proximo": 1}.get(periodo, 0)
    indice = hoje.year * 4 + (hoje.month - 1) // 3 + deslocamento
    ano, trimestre_zero = divmod(indice, 4)
    mes = trimestre_zero * 3 + 1
    inicio_periodo = date(ano, mes, 1)
    fim_periodo = date(ano + (1 if mes == 10 else 0), 1 if mes == 10 else mes + 3, 1)
    return inicio_periodo, date.fromordinal(fim_periodo.toordinal() - 1)


def _escopo(alias="i"):
    if session.get("perfil") == "administrador":
        return "", []
    return f" AND {alias}.centro_custos_id=%s", [session.get("centro_custos_id")]


def _diretorio(avaliacao_id):
    return os.path.join("app", "static", "ipl", str(avaliacao_id))


def _tamanho(arquivo):
    posicao = arquivo.stream.tell()
    arquivo.stream.seek(0, os.SEEK_END)
    tamanho = arquivo.stream.tell()
    arquivo.stream.seek(posicao)
    return tamanho


def _hash(caminho):
    digest = hashlib.sha256()
    with open(caminho, "rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            digest.update(bloco)
    return digest.hexdigest()


def _salvar_evidencia(cursor, avaliacao_id, resposta_id, arquivo, prefixo):
    tamanho = _tamanho(arquivo)
    if not 0 < tamanho <= MAX_EVIDENCIA:
        raise ValueError("Cada evidência deve possuir conteúdo e no máximo 15 MB.")
    diretorio = _diretorio(avaliacao_id)
    nome = UploadService.salvar(arquivo, EXTENSOES_EVIDENCIA, prefixo=prefixo, diretorio=diretorio)
    caminho = os.path.join(UploadService.resolver_diretorio(diretorio), nome)
    nome_original = os.path.basename(arquivo.filename.replace("\\", "/"))[:255]
    cursor.execute("""
        INSERT INTO ipl_evidencias
        (avaliacao_id,resposta_id,nome_original,nome_armazenado,mime_type,tamanho_bytes,hash_sha256,criado_por)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
    """, (avaliacao_id, resposta_id, nome_original, nome, arquivo.mimetype, tamanho, _hash(caminho), session.get("usuario_id")))


def _origem(cursor, centro_custos_id):
    cursor.execute("SELECT id FROM origens WHERE centro_custos_id=%s AND nome=%s AND ativo=1 LIMIT 1", (centro_custos_id, ORIGEM_IPL))
    origem = cursor.fetchone()
    if origem:
        return origem["id"]
    cursor.execute("INSERT INTO origens (nome,descricao,ativo,centro_custos_id) VALUES (%s,%s,1,%s)", (ORIGEM_IPL, "Ações originadas em IPL", centro_custos_id))
    return cursor.lastrowid


def register_ipl_routes(blueprint):
    @blueprint.route("/gestao_ssma/ipl")
    @login_required
    @gestor_ssma_required
    def listar_ipl():
        filtros = {"periodo": request.args.get("periodo", "trimestre_atual"), "status": request.args.get("status", ""), "sort": request.args.get("sort", "data_avaliacao"), "order": request.args.get("order", "desc")}
        if filtros["periodo"] not in {"trimestre_anterior", "trimestre_atual", "trimestre_proximo", "personalizado"}:
            filtros["periodo"] = "trimestre_atual"
        inicio, fim = _resolver_periodo(filtros["periodo"], request.args.get("data_inicio", ""), request.args.get("data_fim", ""))
        filtros.update(data_inicio=inicio.isoformat(), data_fim=fim.isoformat())
        colunas = {"data_avaliacao": "i.data_avaliacao", "periodo": "i.ano", "percentual": "i.percentual", "itens_abaixo_meta": "i.itens_abaixo_meta", "total_acoes": "total_acoes", "status": "i.status"}
        filtros["sort"] = filtros["sort"] if filtros["sort"] in colunas else "data_avaliacao"
        filtros["order"] = filtros["order"] if filtros["order"] in {"asc", "desc"} else "desc"
        direcao = filtros["order"].upper()
        desempate_periodo = f",i.trimestre {direcao}" if filtros["sort"] == "periodo" else ""
        conn = get_db_connection(); cursor = conn.cursor(dictionary=True)
        try:
            where = ["i.ativo=1", "i.data_avaliacao BETWEEN %s AND %s"]
            params = [inicio, fim]
            escopo, escopo_params = _escopo(); where.append("1=1" + escopo); params += escopo_params
            if filtros["status"]:
                where.append("i.status=%s"); params.append(filtros["status"])
            cursor.execute(f"""
                SELECT i.*,u.nome criado_por_nome,COUNT(DISTINCT ra.acao_id) total_acoes,
                       SUM(CASE WHEN a.status NOT IN ('Concluída','Concluida') THEN 1 ELSE 0 END) acoes_pendentes
                FROM ipl_avaliacoes i JOIN usuarios u ON u.id=i.criado_por
                LEFT JOIN ipl_respostas r ON r.avaliacao_id=i.id
                LEFT JOIN ipl_resposta_acoes ra ON ra.resposta_id=r.id
                LEFT JOIN acoes a ON a.id=ra.acao_id AND a.ativo=1
                WHERE {' AND '.join(where)} GROUP BY i.id,u.nome
                ORDER BY {colunas[filtros['sort']]} {direcao}{desempate_periodo},i.id DESC
            """, tuple(params))
            avaliacoes = cursor.fetchall()
            indicadores = {"total": len(avaliacoes), "nota_media": round(sum(float(x["percentual"] or 0) for x in avaliacoes) / len(avaliacoes), 2) if avaliacoes else 0, "abaixo_meta": sum(int(x["itens_abaixo_meta"] or 0) for x in avaliacoes), "acoes": sum(int(x["total_acoes"] or 0) for x in avaliacoes), "pendentes": sum(int(x["acoes_pendentes"] or 0) for x in avaliacoes)}
            return render_template("listar_ipl.html", avaliacoes=avaliacoes, filtros=filtros, indicadores=indicadores)
        finally:
            cursor.close(); conn.close()

    @blueprint.route("/gestao_ssma/ipl/novo", methods=["GET", "POST"])
    @login_required
    @gestor_ssma_required
    def novo_ipl():
        conn = get_db_connection(); cursor = conn.cursor(dictionary=True)
        try:
            centro_custos_id = session.get("centro_custos_id")
            cursor.execute("SELECT id,nome,matricula FROM usuarios WHERE ativo=1 AND (%s='administrador' OR centro_custos_id=%s) ORDER BY nome", (session.get("perfil"), centro_custos_id))
            usuarios = cursor.fetchall()
            if request.method == "GET":
                return render_template("novo_ipl.html", praticas=PRATICAS_IPL, usuarios=usuarios)
            if not centro_custos_id or not request.form.get("data_avaliacao") or not request.form.get("avaliador", "").strip():
                raise ValueError("Informe data e avaliador do IPL.")
            try:
                trimestre = int(request.form.get("trimestre") or 0)
                ano_referencia = int(request.form.get("ano_referencia") or 0)
            except (TypeError, ValueError):
                raise ValueError("Informe corretamente o trimestre e o ano de referência.")
            if trimestre not in {1, 2, 3, 4} or not 2000 <= ano_referencia <= 2100:
                raise ValueError("Informe corretamente o trimestre e o ano de referência.")
            try:
                respostas = json.loads(request.form.get("respostas_json") or "[]")
                tratativas = json.loads(request.form.get("tratativas_json") or "[]")
                participantes_tradimaq = json.loads(
                    request.form.get("participantes_tradimaq_json") or "[]"
                )
            except json.JSONDecodeError:
                raise ValueError("Os dados enviados para o IPL são inválidos.")
            participantes_tradimaq = list(dict.fromkeys(str(item) for item in participantes_tradimaq))
            usuarios_validos = {str(usuario["id"]): usuario for usuario in usuarios}
            if any(usuario_id not in usuarios_validos for usuario_id in participantes_tradimaq):
                raise ValueError("Selecione participantes Tradimaq válidos na lista.")
            catalogo = {p["codigo"]: p for p in PRATICAS_IPL}
            limpas = []
            for resposta in respostas:
                codigo, nivel = str(resposta.get("codigo", "")), resposta.get("nivel")
                if codigo not in catalogo or nivel not in {*PONTOS_IPL, "nao_aplicavel"}:
                    raise ValueError("Foi encontrada uma avaliação inválida.")
                limpas.append((catalogo[codigo], nivel, (resposta.get("consideracoes") or "").strip()))
            if len(limpas) != len(PRATICAS_IPL):
                raise ValueError("Avalie todas as práticas ou marque-as como não aplicáveis.")
            aplicaveis = [x for x in limpas if x[1] != "nao_aplicavel"]
            if not aplicaveis:
                raise ValueError("O IPL precisa possuir ao menos uma prática aplicável.")
            pontos = sum(PONTOS_IPL[nivel] for _, nivel, _ in aplicaveis)
            possiveis = len(aplicaveis) * 5
            percentual = round(pontos / possiveis * 100, 2) if possiveis else 0
            abaixo = sum(1 for _, nivel, _ in aplicaveis if PONTOS_IPL[nivel] / 5 * 100 < 85)
            data_avaliacao = date.fromisoformat(request.form["data_avaliacao"])
            cursor.execute("""
                INSERT INTO ipl_avaliacoes
                (centro_custos_id,data_avaliacao,ano,trimestre,avaliador,
                 participantes_cliente,referencia,observacoes,
                 versao_catalogo,pontos_obtidos,pontos_possiveis,percentual,
                 itens_abaixo_meta,status,criado_por)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'finalizado',%s)
            """, (
                centro_custos_id, data_avaliacao, ano_referencia, trimestre,
                request.form["avaliador"].strip(),
                request.form.get("participantes_cliente") or None,
                request.form.get("referencia") or None,
                request.form.get("observacoes") or None, VERSAO_IPL, pontos,
                possiveis, percentual, abaixo, session.get("usuario_id"),
            ))
            avaliacao_id = cursor.lastrowid
            for usuario_id in participantes_tradimaq:
                cursor.execute(
                    "INSERT INTO ipl_participantes_tradimaq (avaliacao_id,usuario_id) VALUES (%s,%s)",
                    (avaliacao_id, usuario_id),
                )
            resposta_ids = {}
            for pratica, nivel, consideracoes in limpas:
                valor = None if nivel == "nao_aplicavel" else PONTOS_IPL[nivel]
                cursor.execute("INSERT INTO ipl_respostas (avaliacao_id,pratica_codigo,pratica_nome,nivel,pontos,consideracoes) VALUES (%s,%s,%s,%s,%s,%s)", (avaliacao_id, pratica["codigo"], pratica["nome"], nivel, valor, consideracoes or None))
                resposta_ids[pratica["codigo"]] = cursor.lastrowid
            geral = request.files.get("evidencia_geral")
            if geral and geral.filename:
                _salvar_evidencia(cursor, avaliacao_id, None, geral, "ipl_geral")
            origem_id = _origem(cursor, centro_custos_id)
            for tratamento in tratativas:
                codigo = str(tratamento.get("codigo", ""))
                if codigo not in resposta_ids:
                    continue
                for acao in tratamento.get("acoes", []):
                    descricao, responsavel_id, prazo = (acao.get("descricao") or "").strip(), acao.get("responsavel_id"), acao.get("prazo")
                    if not descricao or not responsavel_id or not prazo:
                        raise ValueError("Preencha descrição, responsável e prazo de todas as ações.")
                    pratica = catalogo[codigo]
                    cursor.execute("INSERT INTO acoes (origem_id,centro_custos_id,descricao,responsavel_id,prazo,status,criado_por) VALUES (%s,%s,%s,%s,%s,'Não iniciada',%s)", (origem_id, centro_custos_id, f"IPL - {pratica['nome']}\n\n{descricao}", responsavel_id, prazo, session.get("usuario_id")))
                    cursor.execute("INSERT INTO ipl_resposta_acoes (resposta_id,acao_id) VALUES (%s,%s)", (resposta_ids[codigo], cursor.lastrowid))
            cursor.execute("INSERT INTO ipl_historico (avaliacao_id,usuario_id,evento,descricao) VALUES (%s,%s,'criacao','IPL registrado e finalizado.')", (avaliacao_id, session.get("usuario_id")))
            conn.commit(); flash("IPL registrado com sucesso.", "success")
            return redirect(url_for("main.detalhar_ipl", id=avaliacao_id))
        except (ValueError, UploadValidationError) as exc:
            conn.rollback(); flash(str(exc), "warning")
            return redirect(url_for("main.novo_ipl"))
        finally:
            cursor.close(); conn.close()

    @blueprint.route("/gestao_ssma/ipl/<int:id>")
    @login_required
    @gestor_ssma_required
    def detalhar_ipl(id):
        conn = get_db_connection(); cursor = conn.cursor(dictionary=True)
        try:
            escopo, params = _escopo()
            cursor.execute(f"""
                SELECT i.*,u.nome criado_por_nome
                FROM ipl_avaliacoes i JOIN usuarios u ON u.id=i.criado_por
                WHERE i.id=%s AND i.ativo=1 {escopo}
            """, tuple([id] + params))
            avaliacao = cursor.fetchone()
            if not avaliacao:
                flash("IPL não encontrado no seu escopo.", "warning"); return redirect(url_for("main.listar_ipl"))
            cursor.execute("""SELECT r.*,COUNT(DISTINCT ra.acao_id) total_acoes FROM ipl_respostas r LEFT JOIN ipl_resposta_acoes ra ON ra.resposta_id=r.id WHERE r.avaliacao_id=%s GROUP BY r.id ORDER BY r.pratica_codigo""", (id,))
            respostas = cursor.fetchall()
            cursor.execute("""
                SELECT u.id,u.nome,u.matricula
                FROM ipl_participantes_tradimaq p
                JOIN usuarios u ON u.id=p.usuario_id
                WHERE p.avaliacao_id=%s ORDER BY u.nome
            """, (id,))
            participantes_tradimaq = cursor.fetchall()
            cursor.execute("SELECT * FROM ipl_evidencias WHERE avaliacao_id=%s AND ativo=1 ORDER BY resposta_id,id", (id,)); evidencias = cursor.fetchall()
            return render_template("detalhar_ipl.html", avaliacao=avaliacao, respostas=respostas, evidencias=evidencias, participantes_tradimaq=participantes_tradimaq)
        finally:
            cursor.close(); conn.close()

    @blueprint.route("/gestao_ssma/ipl/<int:id>/evidencia/<int:evidencia_id>")
    @login_required
    @gestor_ssma_required
    def evidencia_ipl(id, evidencia_id):
        conn = get_db_connection(); cursor = conn.cursor(dictionary=True)
        try:
            escopo, params = _escopo()
            cursor.execute(f"SELECT e.* FROM ipl_evidencias e JOIN ipl_avaliacoes i ON i.id=e.avaliacao_id WHERE e.id=%s AND e.avaliacao_id=%s AND e.ativo=1 AND i.ativo=1 {escopo}", tuple([evidencia_id, id] + params)); evidencia = cursor.fetchone()
            if not evidencia:
                flash("Evidência não encontrada.", "warning"); return redirect(url_for("main.detalhar_ipl", id=id))
            return send_from_directory(UploadService.resolver_diretorio(_diretorio(id)), evidencia["nome_armazenado"], as_attachment=not request.args.get("visualizar"), download_name=evidencia["nome_original"])
        finally:
            cursor.close(); conn.close()

    @blueprint.route("/gestao_ssma/ipl/<int:id>/excluir", methods=["POST"])
    @login_required
    @gestor_ssma_required
    def excluir_ipl(id):
        conn = get_db_connection(); cursor = conn.cursor(dictionary=True)
        try:
            escopo, params = _escopo(); cursor.execute(f"UPDATE ipl_avaliacoes i SET ativo=0 WHERE i.id=%s AND i.ativo=1 {escopo}", tuple([id] + params))
            if not cursor.rowcount:
                flash("IPL não encontrado no seu escopo.", "warning")
            else:
                cursor.execute("INSERT INTO ipl_historico (avaliacao_id,usuario_id,evento,descricao) VALUES (%s,%s,'exclusao','IPL removido logicamente da listagem.')", (id, session.get("usuario_id"))); conn.commit(); flash("IPL excluído da listagem; o histórico foi preservado.", "success")
            return redirect(url_for("main.listar_ipl"))
        finally:
            cursor.close(); conn.close()
