import calendar
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from flask import flash, jsonify, redirect, render_template, request, session, url_for

from app.decorators import login_required, module_required
from app.utils.db import get_db_connection


TURNOS = (
    "08:00 às 20:00",
    "20:00 às 08:00",
    "00:00 às 08:00",
    "08:00 às 17:00",
    "17:00 às 00:00",
)
FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")


def _calcular_consumos(registros):
    """Calcula L/h sem usar abastecimentos futuros como referência."""
    anteriores = {}
    historico_equipamento = defaultdict(list)
    historico_tipo = defaultdict(list)
    resultado = []
    for registro in registros:
        item = dict(registro)
        equipamento_id = item["equipamento_id"]
        chave_tipo = (item.get("tipo_id"), item.get("modelo") or "")
        horimetro = Decimal(str(item["horimetro"]))
        litros = Decimal(str(item["litros"]))
        horimetro_anterior = anteriores.get(equipamento_id)
        horas = horimetro - horimetro_anterior if horimetro_anterior is not None else None
        consumo = litros / horas if horas is not None and horas > 0 else None

        base_propria = historico_equipamento[equipamento_id]
        base_tipo = historico_tipo[chave_tipo]
        referencia = None
        origem_referencia = None
        if len(base_propria) >= 2:
            referencia = sum(base_propria, Decimal("0")) / len(base_propria)
            origem_referencia = "Histórico do equipamento"
        elif base_tipo:
            referencia = sum(base_tipo, Decimal("0")) / len(base_tipo)
            origem_referencia = "Equipamentos do mesmo tipo"

        desvio = None
        if consumo is None:
            classificacao = "nao_calculavel"
        elif referencia is None or referencia <= 0:
            classificacao = "sem_referencia"
        else:
            desvio = ((consumo / referencia) - 1) * 100
            if desvio <= 15:
                classificacao = "normal"
            elif desvio <= 30:
                classificacao = "atencao"
            else:
                classificacao = "verificar"

        item.update(
            horimetro_anterior=horimetro_anterior,
            horas_trabalhadas=horas,
            consumo_lh=consumo,
            referencia_lh=referencia,
            origem_referencia=origem_referencia,
            desvio_percentual=desvio,
            classificacao=classificacao,
        )
        resultado.append(item)
        anteriores[equipamento_id] = horimetro
        if consumo is not None and consumo > 0:
            base_propria.append(consumo)
            base_tipo.append(consumo)
    return resultado


def _consumo_diario(calculaveis):
    """Consolida litros e horas dos intervalos válidos pela data do abastecimento."""
    totais = defaultdict(lambda: [Decimal("0"), Decimal("0")])
    for item in calculaveis:
        dia = totais[item["data_abastecimento"]]
        dia[0] += Decimal(str(item["litros"]))
        dia[1] += item["horas_trabalhadas"]
    datas = sorted(totais)
    return (
        [dia.strftime("%d/%m/%Y") for dia in datas],
        [float(totais[dia][0] / totais[dia][1]) for dia in datas],
    )


def _limites_horimetro(registros, data_mapa, mapa_id=None):
    """Retorna os horímetros vizinhos do mapa na sequência cronológica."""
    alvo_id = mapa_id if mapa_id is not None else 10**18
    alvo = (data_mapa, alvo_id)
    limites = defaultdict(
        lambda: {
            "anterior": None,
            "anterior_data": None,
            "posterior": None,
            "posterior_data": None,
        }
    )
    for registro in registros:
        chave = (registro["data_abastecimento"], registro["mapa_id"])
        equipamento_id = registro["equipamento_id"]
        horimetro = Decimal(str(registro["horimetro"]))
        if chave < alvo:
            limites[equipamento_id]["anterior"] = horimetro
            limites[equipamento_id]["anterior_data"] = registro["data_abastecimento"]
        elif chave > alvo and limites[equipamento_id]["posterior"] is None:
            limites[equipamento_id]["posterior"] = horimetro
            limites[equipamento_id]["posterior_data"] = registro["data_abastecimento"]
    return limites


def _horas_maximas_entre_datas(data_anterior, data_atual):
    """Limita o avanço a 24 horas por dia, usando 24 h também no mesmo dia."""
    dias = max(1, (data_atual - data_anterior).days)
    return Decimal(dias * 24)


def _decimal_br(valor):
    texto = (valor or "").strip()
    if not texto:
        return None
    try:
        if "," in texto:
            texto = texto.replace(".", "").replace(",", ".")
        return Decimal(texto)
    except InvalidOperation:
        return None


def _deslocar_mes(referencia, deslocamento):
    indice = referencia.year * 12 + referencia.month - 1 + deslocamento
    return date(indice // 12, indice % 12 + 1, 1)


def _resolver_periodo(periodo, data_inicio="", data_fim=""):
    hoje = datetime.now(FUSO_BRASILIA).date()
    if periodo == "personalizado":
        try:
            inicio = date.fromisoformat(data_inicio)
            fim = date.fromisoformat(data_fim)
            if inicio > fim:
                inicio, fim = fim, inicio
            return inicio.isoformat(), fim.isoformat()
        except (TypeError, ValueError):
            periodo = "mes_atual"
    deslocamento = {"mes_anterior": -1, "mes_atual": 0, "mes_proximo": 1}.get(periodo, 0)
    inicio = _deslocar_mes(hoje, deslocamento)
    fim = date(inicio.year, inicio.month, calendar.monthrange(inicio.year, inicio.month)[1])
    return inicio.isoformat(), fim.isoformat()


def register_pcpm_abastecimentos_routes(blueprint):
    @blueprint.route("/pcpm/abastecimentos/monitoramento", methods=["GET"])
    @login_required
    @module_required("acesso_pcpm")
    def monitoramento_consumo_diesel():
        filtros = {
            "periodo": (request.args.get("periodo") or "mes_atual").strip(),
            "equipamento": request.args.get("equipamento", type=int),
            "modelo": (request.args.get("modelo") or "").strip(),
            "classificacao": (request.args.get("classificacao") or "").strip(),
            "sort": (request.args.get("sort") or "data").strip(),
            "order": (request.args.get("order") or "desc").strip().lower(),
        }
        if filtros["periodo"] not in {"mes_atual", "mes_anterior", "mes_proximo", "personalizado"}:
            filtros["periodo"] = "mes_atual"
        filtros["data_inicio"], filtros["data_fim"] = _resolver_periodo(
            filtros["periodo"],
            (request.args.get("data_inicio") or "").strip(),
            (request.args.get("data_fim") or "").strip(),
        )
        permitidas = {"", "normal", "atencao", "verificar", "nao_calculavel", "sem_referencia"}
        if filtros["classificacao"] not in permitidas:
            filtros["classificacao"] = ""

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT i.id, i.equipamento_id, i.numero_abastecimento, i.horimetro, i.litros,
                   i.observacao, m.id AS mapa_id, m.data_abastecimento,
                   e.codigo_frota, e.marca, e.modelo, te.id AS tipo_id, te.nome AS tipo_nome
              FROM pcpm_abastecimento_itens i
              JOIN pcpm_abastecimento_mapas m ON m.id = i.mapa_id
              JOIN pcpm_equipamentos e ON e.id = i.equipamento_id
              JOIN pcpm_tipos_equipamento te ON te.id = e.tipo_equipamento_id
             WHERE m.status = 'finalizado' AND m.excluido_em IS NULL
             ORDER BY m.data_abastecimento, i.numero_abastecimento, i.id
            """
        )
        todos = _calcular_consumos(cursor.fetchall())
        cursor.execute(
            """
            SELECT e.id, e.codigo_frota, e.marca, e.modelo, te.nome AS tipo_nome
              FROM pcpm_equipamentos e
              JOIN pcpm_tipos_equipamento te ON te.id=e.tipo_equipamento_id
             WHERE e.ativo=1 ORDER BY e.codigo_frota
            """
        )
        equipamentos = cursor.fetchall()
        cursor.execute("SELECT DISTINCT modelo FROM pcpm_equipamentos WHERE ativo=1 AND modelo IS NOT NULL AND TRIM(modelo)<>'' ORDER BY modelo")
        modelos = [linha["modelo"] for linha in cursor.fetchall()]
        conn.close()

        inicio = date.fromisoformat(filtros["data_inicio"])
        fim = date.fromisoformat(filtros["data_fim"])
        consumos = [
            item for item in todos
            if inicio <= item["data_abastecimento"] <= fim
            and (not filtros["equipamento"] or item["equipamento_id"] == filtros["equipamento"])
            and (not filtros["modelo"] or (item.get("modelo") or "") == filtros["modelo"])
            and (not filtros["classificacao"] or item["classificacao"] == filtros["classificacao"])
        ]
        calculaveis = [item for item in consumos if item["consumo_lh"] is not None]
        media = (sum((item["consumo_lh"] for item in calculaveis), Decimal("0")) / len(calculaveis)) if calculaveis else None
        alertas = [item for item in consumos if item["classificacao"] in {"atencao", "verificar"}]
        verificar = [item for item in consumos if item["classificacao"] == "verificar"]

        ranking = defaultdict(lambda: {"codigo_frota": "", "tipo_nome": "", "desvios": [], "alertas": 0})
        for item in calculaveis:
            grupo = ranking[item["equipamento_id"]]
            grupo["codigo_frota"] = item["codigo_frota"]
            grupo["tipo_nome"] = item["tipo_nome"]
            if item["desvio_percentual"] is not None:
                grupo["desvios"].append(item["desvio_percentual"])
            if item["classificacao"] in {"atencao", "verificar"}:
                grupo["alertas"] += 1
        ranking_final = []
        for grupo in ranking.values():
            if grupo["desvios"]:
                grupo["desvio_medio"] = sum(grupo["desvios"], Decimal("0")) / len(grupo["desvios"])
                ranking_final.append(grupo)
        ranking_final.sort(key=lambda x: abs(x["desvio_medio"]), reverse=True)
        rotulos_grafico, consumo_diario = _consumo_diario(calculaveis)

        colunas_ordenacao = {
            "data": "data_abastecimento", "equipamento": "codigo_frota", "modelo": "modelo",
            "tipo": "tipo_nome", "anterior": "horimetro_anterior", "atual": "horimetro",
            "horas": "horas_trabalhadas", "litros": "litros", "consumo": "consumo_lh",
            "referencia": "referencia_lh", "desvio": "desvio_percentual", "classificacao": "classificacao",
        }
        if filtros["sort"] not in colunas_ordenacao:
            filtros["sort"] = "data"
        if filtros["order"] not in {"asc", "desc"}:
            filtros["order"] = "desc"
        atributo = colunas_ordenacao[filtros["sort"]]
        preenchidos = [item for item in consumos if item.get(atributo) is not None]
        vazios = [item for item in consumos if item.get(atributo) is None]
        preenchidos.sort(key=lambda item: item.get(atributo), reverse=filtros["order"] == "desc")
        consumos_ordenados = preenchidos + vazios
        por_pagina = 50
        total_registros = len(consumos_ordenados)
        total_paginas = max(1, (total_registros + por_pagina - 1) // por_pagina)
        pagina = request.args.get("page", default=1, type=int) or 1
        pagina = min(max(pagina, 1), total_paginas)
        inicio_pagina = (pagina - 1) * por_pagina
        consumos_paginados = consumos_ordenados[inicio_pagina:inicio_pagina + por_pagina]
        paginacao = {
            "pagina": pagina,
            "por_pagina": por_pagina,
            "total_registros": total_registros,
            "total_paginas": total_paginas,
            "inicio": inicio_pagina + 1 if total_registros else 0,
            "fim": min(inicio_pagina + por_pagina, total_registros),
        }
        equipamento_selecionado = next((e for e in equipamentos if e["id"] == filtros["equipamento"]), None)

        kpis = {
            "total_litros": sum((Decimal(str(item["litros"])) for item in consumos), Decimal("0")),
            "consumo_medio": media,
            "abastecimentos": len(consumos),
            "alertas": len(alertas),
            "verificar": len(verificar),
        }
        return render_template(
            "pcpm_abastecimento_monitoramento.html",
            filtros=filtros, equipamentos=equipamentos, modelos=modelos,
            equipamento_selecionado=equipamento_selecionado,
            consumos=consumos_paginados, consumo_diario=consumo_diario, paginacao=paginacao,
            rotulos_grafico=rotulos_grafico, ranking=ranking_final[:8], kpis=kpis,
        )

    @blueprint.route("/pcpm/abastecimentos", methods=["GET"])
    @login_required
    @module_required("acesso_pcpm")
    def listar_mapas_abastecimento():
        filtros = {
            "periodo": (request.args.get("periodo") or "mes_atual").strip(),
            "status": (request.args.get("status") or "").strip(),
            "responsavel": (request.args.get("responsavel") or "").strip(),
            "sort": (request.args.get("sort") or "data").strip(),
            "order": (request.args.get("order") or "desc").strip().lower(),
        }
        if filtros["periodo"] not in {"mes_atual", "mes_anterior", "mes_proximo", "personalizado"}:
            filtros["periodo"] = "mes_atual"
        filtros["data_inicio"], filtros["data_fim"] = _resolver_periodo(
            filtros["periodo"],
            (request.args.get("data_inicio") or "").strip(),
            (request.args.get("data_fim") or "").strip(),
        )
        if filtros["status"] not in {"", "rascunho", "finalizado", "cancelado"}:
            filtros["status"] = ""

        colunas_ordenacao = {
            "id": "m.id",
            "data": "m.data_abastecimento",
            "responsavel": "u.nome",
            "turno": "m.turno",
            "equipamentos": "total_equipamentos",
            "abastecimentos": "total_abastecimentos",
            "litros": "total_litros",
            "status": "m.status",
        }
        if filtros["sort"] not in colunas_ordenacao:
            filtros["sort"] = "data"
        if filtros["order"] not in {"asc", "desc"}:
            filtros["order"] = "desc"
        ordenacao = colunas_ordenacao[filtros["sort"]]
        direcao = filtros["order"].upper()

        where = ["m.excluido_em IS NULL", "m.data_abastecimento BETWEEN %s AND %s"]
        params = [filtros["data_inicio"], filtros["data_fim"]]
        if filtros["status"]:
            where.append("m.status = %s")
            params.append(filtros["status"])
        if filtros["responsavel"]:
            where.append("(u.nome LIKE %s OR u.matricula LIKE %s)")
            busca = f"%{filtros['responsavel']}%"
            params.extend([busca, busca])

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            f"""
            SELECT m.id, m.data_abastecimento, m.turno, m.status, m.criado_em, m.atualizado_em,
                   u.nome AS responsavel_nome, u.matricula AS responsavel_matricula,
                   criador.nome AS criado_por_nome,
                   COUNT(DISTINCT i.equipamento_id) AS total_equipamentos,
                   COUNT(i.id) AS total_abastecimentos,
                   COALESCE(SUM(i.litros), 0) AS total_litros
              FROM pcpm_abastecimento_mapas m
              JOIN usuarios u ON u.id = m.responsavel_id
              LEFT JOIN usuarios criador ON criador.id = m.criado_por_id
              LEFT JOIN pcpm_abastecimento_itens i ON i.mapa_id = m.id
             WHERE {' AND '.join(where)}
             GROUP BY m.id, m.data_abastecimento, m.turno, m.status, m.criado_em, m.atualizado_em,
                      u.nome, u.matricula, criador.nome
             ORDER BY {ordenacao} {direcao}, m.id DESC
            """,
            tuple(params),
        )
        mapas = cursor.fetchall()
        conn.close()
        return render_template("pcpm_abastecimentos.html", mapas=mapas, filtros=filtros)

    @blueprint.route("/pcpm/abastecimentos/<int:mapa_id>", methods=["GET"])
    @login_required
    @module_required("acesso_pcpm")
    def visualizar_mapa_abastecimento(mapa_id):
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT m.id, m.data_abastecimento, m.turno, m.status, m.criado_em, m.atualizado_em,
                   u.nome AS responsavel_nome, u.matricula AS responsavel_matricula,
                   criador.nome AS criado_por_nome
              FROM pcpm_abastecimento_mapas m
              JOIN usuarios u ON u.id = m.responsavel_id
              LEFT JOIN usuarios criador ON criador.id = m.criado_por_id
             WHERE m.id = %s AND m.excluido_em IS NULL
            """,
            (mapa_id,),
        )
        mapa = cursor.fetchone()
        if not mapa:
            conn.close()
            flash("Mapa de abastecimento não encontrado.", "warning")
            return redirect(url_for("main.listar_mapas_abastecimento"))
        cursor.execute(
            """
            SELECT i.numero_abastecimento, i.horimetro, i.litros, i.observacao,
                   e.codigo_frota, e.marca, e.modelo, te.nome AS tipo_nome
              FROM pcpm_abastecimento_itens i
              JOIN pcpm_equipamentos e ON e.id = i.equipamento_id
              JOIN pcpm_tipos_equipamento te ON te.id = e.tipo_equipamento_id
             WHERE i.mapa_id = %s
             ORDER BY e.codigo_frota, i.numero_abastecimento
            """,
            (mapa_id,),
        )
        itens = cursor.fetchall()
        conn.close()
        mapa["total_litros"] = sum((Decimal(str(item["litros"])) for item in itens), Decimal("0"))
        mapa["total_equipamentos"] = len({item["codigo_frota"] for item in itens})
        return render_template("pcpm_abastecimento_detalhe.html", mapa=mapa, itens=itens)

    @blueprint.route("/pcpm/abastecimentos/<int:mapa_id>/excluir", methods=["POST"])
    @login_required
    @module_required("acesso_pcpm")
    def excluir_mapa_abastecimento(mapa_id):
        justificativa = (request.form.get("justificativa") or "").strip()
        if len(justificativa) < 5:
            flash("Informe uma justificativa com pelo menos 5 caracteres.", "warning")
            return redirect(url_for("main.listar_mapas_abastecimento"))
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE pcpm_abastecimento_mapas
               SET excluido_em = NOW(), excluido_por = %s, exclusao_justificativa = %s
             WHERE id = %s AND excluido_em IS NULL
            """,
            (session.get("usuario_id"), justificativa[:500], mapa_id),
        )
        alterados = cursor.rowcount
        conn.commit()
        conn.close()
        if alterados:
            flash("Mapa excluído logicamente com sucesso.", "success")
        else:
            flash("Mapa não encontrado ou já excluído.", "warning")
        return redirect(url_for("main.listar_mapas_abastecimento"))

    @blueprint.route("/pcpm/abastecimentos/limites-horimetro", methods=["GET"])
    @login_required
    @module_required("acesso_pcpm")
    def limites_horimetro_abastecimento():
        data_texto = (request.args.get("data") or "").strip()
        mapa_id = request.args.get("mapa_id", type=int)
        try:
            data_mapa = date.fromisoformat(data_texto)
        except ValueError:
            return jsonify({"erro": "Data do abastecimento inválida."}), 400

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        params = []
        exclusao_mapa = ""
        if mapa_id:
            exclusao_mapa = "AND m.id <> %s"
            params.append(mapa_id)
        cursor.execute(
            f"""
            SELECT i.equipamento_id, i.horimetro, i.numero_abastecimento,
                   i.id AS item_id, m.id AS mapa_id, m.data_abastecimento
              FROM pcpm_abastecimento_itens i
              JOIN pcpm_abastecimento_mapas m ON m.id = i.mapa_id
             WHERE m.status = 'finalizado'
               AND m.excluido_em IS NULL
               {exclusao_mapa}
             ORDER BY m.data_abastecimento, m.id, i.numero_abastecimento, i.id
            """,
            tuple(params),
        )
        limites = _limites_horimetro(cursor.fetchall(), data_mapa, mapa_id)
        conn.close()

        resposta = {}
        for equipamento_id, limite in limites.items():
            anterior = limite["anterior"]
            anterior_data = limite["anterior_data"]
            posterior = limite["posterior"]
            posterior_data = limite["posterior_data"]
            maximo = None
            if anterior is not None and anterior_data is not None:
                maximo = anterior + _horas_maximas_entre_datas(anterior_data, data_mapa)
            resposta[str(equipamento_id)] = {
                "anterior": str(anterior) if anterior is not None else None,
                "anterior_data": anterior_data.isoformat() if anterior_data else None,
                "maximo": str(maximo) if maximo is not None else None,
                "posterior": str(posterior) if posterior is not None else None,
                "posterior_data": posterior_data.isoformat() if posterior_data else None,
            }
        return jsonify({"limites": resposta})

    @blueprint.route("/pcpm/abastecimentos/novo", methods=["GET"])
    @login_required
    @module_required("acesso_pcpm")
    def novo_mapa_abastecimento():
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        mapa_id = request.args.get("mapa_id", type=int)
        mapa = None
        valores = {}
        cursor.execute(
            """
            SELECT id, matricula, nome
              FROM usuarios
             WHERE ativo = 1
             ORDER BY nome
            """
        )
        colaboradores = cursor.fetchall()
        data_mapa_edicao = None
        if mapa_id:
            cursor.execute(
                "SELECT data_abastecimento FROM pcpm_abastecimento_mapas WHERE id=%s AND excluido_em IS NULL",
                (mapa_id,),
            )
            mapa_existente = cursor.fetchone()
            if not mapa_existente:
                conn.close()
                flash("Mapa não encontrado ou excluído.", "warning")
                return redirect(url_for("main.listar_mapas_abastecimento"))
            data_mapa_edicao = mapa_existente["data_abastecimento"]
        cursor.execute(
            """
            SELECT e.id,
                   e.codigo_frota,
                   e.marca,
                   e.modelo,
                   e.capacidade_tanque_litros,
                   te.nome AS tipo_nome,
                   te.tag AS tipo_tag,
                   (
                       SELECT i.horimetro
                         FROM pcpm_abastecimento_itens i
                         JOIN pcpm_abastecimento_mapas m ON m.id = i.mapa_id
                        WHERE i.equipamento_id = e.id
                          AND m.status = 'finalizado'
                          AND m.excluido_em IS NULL
                          AND (
                                %s IS NULL
                                OR m.data_abastecimento < %s
                                OR (m.data_abastecimento = %s AND m.id < %s)
                              )
                        ORDER BY m.data_abastecimento DESC, m.id DESC,
                                 i.numero_abastecimento DESC, i.id DESC
                        LIMIT 1
                   ) AS ultimo_horimetro
              FROM pcpm_equipamentos e
              JOIN pcpm_tipos_equipamento te ON te.id = e.tipo_equipamento_id
             WHERE e.ativo = 1
               AND te.ativo = 1
             ORDER BY e.codigo_frota, te.nome
            """,
            (mapa_id, data_mapa_edicao, data_mapa_edicao, mapa_id),
        )
        equipamentos = cursor.fetchall()
        if mapa_id:
            cursor.execute(
                """
                SELECT m.id, m.data_abastecimento, m.responsavel_id, m.turno, m.status,
                       u.nome AS responsavel_nome, u.matricula AS responsavel_matricula
                  FROM pcpm_abastecimento_mapas m
                  JOIN usuarios u ON u.id = m.responsavel_id
                 WHERE m.id = %s AND m.excluido_em IS NULL
                """,
                (mapa_id,),
            )
            mapa = cursor.fetchone()
            if not mapa:
                conn.close()
                flash("Mapa não encontrado ou excluído.", "warning")
                return redirect(url_for("main.listar_mapas_abastecimento"))
            cursor.execute(
                """
                SELECT equipamento_id, numero_abastecimento, horimetro, litros, observacao
                  FROM pcpm_abastecimento_itens
                 WHERE mapa_id = %s
                """,
                (mapa_id,),
            )
            for item in cursor.fetchall():
                equipamento = valores.setdefault(item["equipamento_id"], {"abastecimentos": {}})
                equipamento["abastecimentos"][item["numero_abastecimento"]] = item
                if item.get("observacao"):
                    equipamento["observacao"] = item["observacao"]
        conn.close()
        return render_template(
            "pcpm_abastecimento_novo.html",
            colaboradores=colaboradores,
            equipamentos=equipamentos,
            turnos=TURNOS,
            mapa=mapa,
            valores=valores,
        )

    @blueprint.route("/pcpm/abastecimentos/salvar", methods=["POST"])
    @login_required
    @module_required("acesso_pcpm")
    def salvar_mapa_abastecimento():
        acao = (request.form.get("acao") or "finalizar").strip()
        status = "rascunho" if acao == "rascunho" else "finalizado"
        data_texto = (request.form.get("data_abastecimento") or "").strip()
        responsavel_id = request.form.get("responsavel_id")
        turno = (request.form.get("turno") or "").strip()
        mapa_id = request.form.get("mapa_id", type=int)

        if not data_texto or not responsavel_id or turno not in TURNOS:
            flash("Informe a data, selecione o responsável e escolha o turno.", "warning")
            return redirect(url_for("main.novo_mapa_abastecimento"))
        try:
            data_abastecimento = datetime.strptime(data_texto, "%Y-%m-%d").date()
        except ValueError:
            flash("Data do abastecimento inválida.", "warning")
            return redirect(url_for("main.novo_mapa_abastecimento"))

        ids = request.form.getlist("equipamento_id[]")
        lancamentos = []
        erros = []
        abastecimentos_por_equipamento = {}
        for equipamento_id in ids:
            observacao = (request.form.get(f"observacao_{equipamento_id}") or "").strip()[:500] or None
            for numero in (1, 2):
                horimetro_raw = request.form.get(f"horimetro_{numero}_{equipamento_id}")
                litros_raw = request.form.get(f"litros_{numero}_{equipamento_id}")
                horimetro = _decimal_br(horimetro_raw)
                litros = _decimal_br(litros_raw)
                tem_horimetro = bool((horimetro_raw or "").strip())
                tem_litros = bool((litros_raw or "").strip())
                if tem_horimetro != tem_litros:
                    erros.append(
                        f"Equipamento #{equipamento_id}: preencha horímetro e litros "
                        f"do {numero}º abastecimento juntos."
                    )
                    continue
                if not tem_horimetro:
                    continue
                if horimetro is None or horimetro < 0 or litros is None or litros <= 0:
                    erros.append(f"Equipamento #{equipamento_id}: há valor inválido no {numero}º abastecimento.")
                    continue
                lancamentos.append((int(equipamento_id), numero, horimetro, litros, observacao))
                abastecimentos_por_equipamento.setdefault(int(equipamento_id), {})[numero] = horimetro

        if erros:
            flash(erros[0], "warning")
            return redirect(url_for("main.novo_mapa_abastecimento"))
        if status == "finalizado" and not lancamentos:
            flash("Informe ao menos um abastecimento antes de salvar o mapa.", "warning")
            return redirect(url_for("main.novo_mapa_abastecimento"))

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT id FROM usuarios WHERE id = %s AND ativo = 1", (responsavel_id,))
            if not cursor.fetchone():
                raise ValueError("Responsável pelo abastecimento inválido ou inativo.")
            equipamento_ids = sorted({item[0] for item in lancamentos})
            equipamentos_validos = {}
            if equipamento_ids:
                placeholders = ",".join(["%s"] * len(equipamento_ids))
                cursor.execute(
                    f"""
                    SELECT id, codigo_frota, capacidade_tanque_litros
                      FROM pcpm_equipamentos
                     WHERE ativo = 1 AND id IN ({placeholders})
                    """,
                    equipamento_ids,
                )
                equipamentos_validos = {item["id"]: item for item in cursor.fetchall()}
                if set(equipamentos_validos) != set(equipamento_ids):
                    raise ValueError("Um dos equipamentos selecionados não está ativo.")

            if status == "finalizado" and equipamento_ids:
                for equipamento_id, numero, _horimetro, litros, _observacao in lancamentos:
                    equipamento = equipamentos_validos[equipamento_id]
                    capacidade = equipamento["capacidade_tanque_litros"]
                    if capacidade is not None and litros > Decimal(str(capacidade)):
                        raise ValueError(
                            f"{equipamento['codigo_frota']}: os litros do {numero}º abastecimento "
                            f"não podem superar a capacidade do tanque ({capacidade} L)."
                        )
                placeholders = ",".join(["%s"] * len(equipamento_ids))
                params_historico = list(equipamento_ids)
                exclusao_mapa = "AND m.id <> %s" if mapa_id else ""
                if mapa_id:
                    params_historico.append(mapa_id)
                cursor.execute(
                    f"""
                    SELECT i.equipamento_id, i.horimetro, i.numero_abastecimento,
                           i.id AS item_id, m.id AS mapa_id, m.data_abastecimento
                      FROM pcpm_abastecimento_itens i
                      JOIN pcpm_abastecimento_mapas m ON m.id = i.mapa_id
                     WHERE m.status = 'finalizado'
                       AND m.excluido_em IS NULL
                       AND i.equipamento_id IN ({placeholders})
                       {exclusao_mapa}
                     ORDER BY m.data_abastecimento, m.id, i.numero_abastecimento, i.id
                    """,
                    tuple(params_historico),
                )
                limites_historicos = _limites_horimetro(cursor.fetchall(), data_abastecimento, mapa_id)
                for equipamento_id, abastecimentos in abastecimentos_por_equipamento.items():
                    codigo = equipamentos_validos[equipamento_id]["codigo_frota"]
                    primeiro = abastecimentos.get(1)
                    segundo = abastecimentos.get(2)
                    limites = limites_historicos.get(equipamento_id, {})
                    anterior = limites.get("anterior")
                    anterior_data = limites.get("anterior_data")
                    posterior = limites.get("posterior")
                    ultimo_informado = segundo if segundo is not None else primeiro
                    if segundo is not None and primeiro is None:
                        raise ValueError(
                            f"{codigo}: informe o 1º abastecimento antes de preencher o 2º abastecimento."
                        )
                    if primeiro is not None and anterior is not None and primeiro < anterior:
                        raise ValueError(
                            f"{codigo}: o horímetro do 1º abastecimento ({primeiro}) não pode ser menor "
                            f"que o último registrado ({anterior})."
                        )
                    if segundo is not None and segundo <= primeiro:
                        raise ValueError(
                            f"{codigo}: o horímetro do 2º abastecimento deve ser maior que o do 1º abastecimento."
                        )
                    if segundo is not None and segundo - primeiro > Decimal("24"):
                        raise ValueError(
                            f"{codigo}: entre o 1º e o 2º abastecimento do mesmo dia, "
                            "o horímetro pode avançar no máximo 24 horas."
                        )
                    if ultimo_informado is not None and anterior is not None and anterior_data is not None:
                        horas_disponiveis = _horas_maximas_entre_datas(anterior_data, data_abastecimento)
                        maximo_permitido = anterior + horas_disponiveis
                        if ultimo_informado > maximo_permitido:
                            raise ValueError(
                                f"{codigo}: desde {anterior_data.strftime('%d/%m/%Y')}, o horímetro "
                                f"pode avançar no máximo {horas_disponiveis} horas. "
                                f"Último registro: {anterior}. Máximo permitido: {maximo_permitido}."
                            )
                    if ultimo_informado is not None and posterior is not None and ultimo_informado > posterior:
                        raise ValueError(
                            f"{codigo}: o horímetro informado ({ultimo_informado}) não pode ser maior "
                            f"que o próximo registro cronológico ({posterior})."
                        )

            if mapa_id:
                cursor.execute(
                    "SELECT id FROM pcpm_abastecimento_mapas WHERE id = %s AND excluido_em IS NULL FOR UPDATE",
                    (mapa_id,),
                )
                if not cursor.fetchone():
                    raise ValueError("Mapa não encontrado ou excluído.")
                cursor.execute(
                    """
                    UPDATE pcpm_abastecimento_mapas
                       SET data_abastecimento = %s, responsavel_id = %s, turno = %s, status = %s
                     WHERE id = %s
                    """,
                    (data_abastecimento, responsavel_id, turno, status, mapa_id),
                )
                cursor.execute("DELETE FROM pcpm_abastecimento_itens WHERE mapa_id = %s", (mapa_id,))
            else:
                cursor.execute(
                    """
                    INSERT INTO pcpm_abastecimento_mapas
                        (data_abastecimento, responsavel_id, turno, status, criado_por_id)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (data_abastecimento, responsavel_id, turno, status, session.get("usuario_id")),
                )
                mapa_id = cursor.lastrowid
            if lancamentos:
                cursor.executemany(
                    """
                    INSERT INTO pcpm_abastecimento_itens
                        (mapa_id, equipamento_id, numero_abastecimento, horimetro, litros, observacao)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    [(mapa_id, *item) for item in lancamentos],
                )
            conn.commit()
        except Exception as exc:
            conn.rollback()
            conn.close()
            flash(str(exc) if isinstance(exc, ValueError) else "Não foi possível salvar o mapa.", "danger")
            return redirect(url_for("main.novo_mapa_abastecimento", mapa_id=mapa_id) if mapa_id else url_for("main.novo_mapa_abastecimento"))
        conn.close()
        flash("Mapa salvo como rascunho." if status == "rascunho" else "Mapa de abastecimento salvo com sucesso.", "success")
        if status == "rascunho":
            return redirect(url_for("main.novo_mapa_abastecimento", mapa_id=mapa_id))
        return redirect(url_for("main.listar_mapas_abastecimento"))
