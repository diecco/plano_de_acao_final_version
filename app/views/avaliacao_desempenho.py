from datetime import date, datetime

from flask import flash, redirect, render_template, request, session, url_for

from app.decorators import gestor_rh_required, login_required
from app.utils.avaliacao_desempenho_catalogo import (
    CLASSIFICACOES_AVALIACAO_DESEMPENHO,
    CLASSIFICACOES_COM_JUSTIFICATIVA,
    CLASSIFICACOES_VALIDAS,
    CRITERIOS_AVALIACAO_DESEMPENHO,
)
from app.utils.db import get_db_connection


STATUS_CICLO = {"aberto", "encerrado", "cancelado"}


def carregar_acesso_avaliacoes_desempenho():
    """Informa à sidebar se o usuário possui avaliações efetivamente atribuídas."""
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return {"tem_avaliacoes_desempenho_atribuidas": False}

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT 1 FROM avaliacoes_desempenho WHERE avaliador_id=%s LIMIT 1",
            (usuario_id,),
        )
        return {"tem_avaliacoes_desempenho_atribuidas": cursor.fetchone() is not None}
    except Exception:
        return {"tem_avaliacoes_desempenho_atribuidas": False}
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _obter_avaliacao(cursor, avaliacao_id):
    cursor.execute(
        """
        SELECT av.*, c.nome ciclo_nome, c.periodo_inicio, c.periodo_fim,
               c.prazo, c.status ciclo_status,
               avaliador.nome avaliador_nome,
               avaliado.nome avaliado_nome, avaliado.matricula avaliado_matricula,
               avaliado.centro_custos_id avaliado_centro_custos_id,
               cc.codigo centro_custos_codigo,
               cc.descricao centro_custos_descricao,
               ca.nome cargo_nome
          FROM avaliacoes_desempenho av
          JOIN avaliacao_desempenho_ciclos c ON c.id = av.ciclo_id
          JOIN usuarios avaliador ON avaliador.id = av.avaliador_id
          JOIN usuarios avaliado ON avaliado.id = av.avaliado_id
          LEFT JOIN centros_custos cc ON cc.id = avaliado.centro_custos_id
          LEFT JOIN cargos ca ON ca.id = avaliado.cargo_id
         WHERE av.id = %s
        """,
        (avaliacao_id,),
    )
    return cursor.fetchone()


def register_avaliacao_desempenho_routes(blueprint):
    @blueprint.route("/recursos_humanos/avaliacoes_desempenho")
    @login_required
    @gestor_rh_required
    def ciclos_avaliacao_desempenho():
        status = (request.args.get("status") or "").strip()
        colunas_ordenacao = {
            "nome": "c.nome",
            "periodo": "c.periodo_inicio",
            "prazo": "c.prazo",
            "total": "total_avaliacoes",
            "progresso": "concluidas",
            "status": "c.status",
        }
        sort = request.args.get("sort", "prazo")
        order = request.args.get("order", "desc")
        sort = sort if sort in colunas_ordenacao else "prazo"
        order = order if order in {"asc", "desc"} else "desc"
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            params = []
            filtro = ""
            if status in STATUS_CICLO:
                filtro = "WHERE c.status = %s"
                params.append(status)
            cursor.execute(
                f"""
                SELECT c.*, criador.nome criado_por_nome,
                       COUNT(av.id) total_avaliacoes,
                       SUM(av.status = 'concluida') concluidas,
                       SUM(av.status = 'em_andamento') em_andamento,
                       SUM(av.status = 'pendente') pendentes
                  FROM avaliacao_desempenho_ciclos c
                  JOIN usuarios criador ON criador.id = c.criado_por
                  LEFT JOIN avaliacoes_desempenho av ON av.ciclo_id = c.id
                 {filtro}
                 GROUP BY c.id, criador.nome
                 ORDER BY {colunas_ordenacao[sort]} {order.upper()}, c.id DESC
                """,
                tuple(params),
            )
            ciclos = cursor.fetchall()
            indicadores = {
                "ciclos": len(ciclos),
                "avaliacoes": sum(int(item["total_avaliacoes"] or 0) for item in ciclos),
                "concluidas": sum(int(item["concluidas"] or 0) for item in ciclos),
                "pendentes": sum(int(item["pendentes"] or 0) for item in ciclos),
            }
            return render_template(
                "avaliacao_desempenho_ciclos.html",
                ciclos=ciclos,
                indicadores=indicadores,
                status=status,
                sort=sort,
                order=order,
            )
        finally:
            cursor.close()
            conn.close()

    @blueprint.route("/recursos_humanos/avaliacoes_desempenho/novo", methods=["GET", "POST"])
    @login_required
    @gestor_rh_required
    def novo_ciclo_avaliacao_desempenho():
        if request.method == "GET":
            return render_template("avaliacao_desempenho_novo_ciclo.html")

        nome = (request.form.get("nome") or "").strip()
        try:
            periodo_inicio = date.fromisoformat(request.form.get("periodo_inicio") or "")
            periodo_fim = date.fromisoformat(request.form.get("periodo_fim") or "")
            prazo = date.fromisoformat(request.form.get("prazo") or "")
        except ValueError:
            flash("Informe corretamente o período e o prazo do ciclo.", "warning")
            return redirect(url_for("main.novo_ciclo_avaliacao_desempenho"))
        if not nome:
            flash("Informe o nome do ciclo.", "warning")
            return redirect(url_for("main.novo_ciclo_avaliacao_desempenho"))
        if periodo_inicio > periodo_fim:
            flash("O início do período não pode ser posterior ao seu término.", "warning")
            return redirect(url_for("main.novo_ciclo_avaliacao_desempenho"))

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO avaliacao_desempenho_ciclos
                    (nome, periodo_inicio, periodo_fim, prazo, status, criado_por)
                VALUES (%s, %s, %s, %s, 'aberto', %s)
                """,
                (nome, periodo_inicio, periodo_fim, prazo, session["usuario_id"]),
            )
            ciclo_id = cursor.lastrowid
            conn.commit()
            flash("Ciclo de avaliação aberto com sucesso.", "success")
            return redirect(url_for("main.detalhar_ciclo_avaliacao_desempenho", ciclo_id=ciclo_id))
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            conn.close()

    @blueprint.route("/recursos_humanos/avaliacoes_desempenho/<int:ciclo_id>")
    @login_required
    @gestor_rh_required
    def detalhar_ciclo_avaliacao_desempenho(ciclo_id):
        colunas_ordenacao = {
            "lider": "avaliador.nome",
            "matricula": "avaliado.matricula",
            "avaliado": "avaliado.nome",
            "status": "av.status",
        }
        sort = request.args.get("sort", "lider")
        order = request.args.get("order", "asc")
        sort = sort if sort in colunas_ordenacao else "lider"
        order = order if order in {"asc", "desc"} else "asc"
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM avaliacao_desempenho_ciclos WHERE id=%s", (ciclo_id,))
            ciclo = cursor.fetchone()
            if not ciclo:
                flash("Ciclo de avaliação não encontrado.", "warning")
                return redirect(url_for("main.ciclos_avaliacao_desempenho"))
            escopo = "" if session.get("perfil") == "administrador" else " AND centro_custos_id=%s"
            escopo_params = () if not escopo else (session.get("centro_custos_id"),)
            cursor.execute(
                f"""
                SELECT id, nome, matricula
                  FROM usuarios
                 WHERE ativo=1 AND tem_acesso_sistema=1
                   AND pode_ser_lider_avaliacao=1
                   {escopo}
                 ORDER BY nome
                """,
                escopo_params,
            )
            lideres = cursor.fetchall()
            cursor.execute(
                f"""
                SELECT u.id, u.nome, u.matricula, cc.codigo centro_custos_codigo,
                       cc.descricao centro_custos_descricao, ca.nome cargo_nome
                  FROM usuarios u
                  LEFT JOIN centros_custos cc ON cc.id=u.centro_custos_id
                  LEFT JOIN cargos ca ON ca.id=u.cargo_id
                 WHERE u.ativo=1
                   {'' if session.get('perfil') == 'administrador' else 'AND u.centro_custos_id=%s'}
                 ORDER BY u.nome
                """,
                escopo_params,
            )
            colaboradores = cursor.fetchall()
            escopo_avaliacoes = (
                "" if session.get("perfil") == "administrador"
                else " AND avaliado.centro_custos_id=%s"
            )
            params_avaliacoes = [ciclo_id]
            if escopo_avaliacoes:
                params_avaliacoes.append(session.get("centro_custos_id"))
            cursor.execute(
                f"""
                SELECT av.*, avaliador.nome avaliador_nome,
                       avaliado.nome avaliado_nome, avaliado.matricula avaliado_matricula
                  FROM avaliacoes_desempenho av
                  JOIN usuarios avaliador ON avaliador.id=av.avaliador_id
                  JOIN usuarios avaliado ON avaliado.id=av.avaliado_id
                 WHERE av.ciclo_id=%s {escopo_avaliacoes}
                 ORDER BY {colunas_ordenacao[sort]} {order.upper()}, avaliado.nome
                """,
                tuple(params_avaliacoes),
            )
            avaliacoes = cursor.fetchall()
            return render_template(
                "avaliacao_desempenho_ciclo_detalhe.html",
                ciclo=ciclo,
                lideres=lideres,
                colaboradores=colaboradores,
                avaliacoes=avaliacoes,
                sort=sort,
                order=order,
            )
        finally:
            cursor.close()
            conn.close()

    @blueprint.post("/recursos_humanos/avaliacoes_desempenho/<int:ciclo_id>/atribuir")
    @login_required
    @gestor_rh_required
    def atribuir_avaliacoes_desempenho(ciclo_id):
        lider_id = request.form.get("lider_id", type=int)
        avaliados_ids = sorted(set(request.form.getlist("avaliados_ids", type=int)))
        if not lider_id or not avaliados_ids:
            flash("Selecione o líder e ao menos um colaborador.", "warning")
            return redirect(url_for("main.detalhar_ciclo_avaliacao_desempenho", ciclo_id=ciclo_id))

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT status FROM avaliacao_desempenho_ciclos WHERE id=%s", (ciclo_id,))
            ciclo = cursor.fetchone()
            if not ciclo or ciclo["status"] != "aberto":
                raise ValueError("Somente ciclos abertos recebem novas atribuições.")
            escopo_lider = "" if session.get("perfil") == "administrador" else " AND centro_custos_id=%s"
            params_lider = [lider_id]
            if escopo_lider:
                params_lider.append(session.get("centro_custos_id"))
            cursor.execute(
                f"""
                SELECT id FROM usuarios
                 WHERE id=%s AND ativo=1 AND tem_acesso_sistema=1
                   AND pode_ser_lider_avaliacao=1
                   {escopo_lider}
                """,
                tuple(params_lider),
            )
            if not cursor.fetchone():
                raise ValueError("O líder selecionado não está habilitado para avaliações.")
            marcadores = ",".join(["%s"] * len(avaliados_ids))
            escopo_avaliados = "" if session.get("perfil") == "administrador" else " AND centro_custos_id=%s"
            params_avaliados = list(avaliados_ids)
            if escopo_avaliados:
                params_avaliados.append(session.get("centro_custos_id"))
            cursor.execute(
                f"SELECT id FROM usuarios WHERE ativo=1 AND id IN ({marcadores}) {escopo_avaliados}",
                tuple(params_avaliados),
            )
            validos = {item["id"] for item in cursor.fetchall()}
            criadas = 0
            ignoradas = 0
            for avaliado_id in avaliados_ids:
                if avaliado_id not in validos or avaliado_id == lider_id:
                    ignoradas += 1
                    continue
                cursor.execute(
                    """
                    INSERT IGNORE INTO avaliacoes_desempenho
                        (ciclo_id, avaliador_id, avaliado_id, status, atribuido_por)
                    VALUES (%s, %s, %s, 'pendente', %s)
                    """,
                    (ciclo_id, lider_id, avaliado_id, session["usuario_id"]),
                )
                if cursor.rowcount:
                    criadas += 1
                else:
                    ignoradas += 1
            conn.commit()
            flash(
                f"{criadas} avaliação(ões) atribuída(s). "
                f"{ignoradas} registro(s) ignorado(s) por duplicidade ou inconsistência.",
                "success" if criadas else "warning",
            )
        except ValueError as exc:
            conn.rollback()
            flash(str(exc), "warning")
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            conn.close()
        return redirect(url_for("main.detalhar_ciclo_avaliacao_desempenho", ciclo_id=ciclo_id))

    @blueprint.post("/recursos_humanos/avaliacoes_desempenho/<int:ciclo_id>/status")
    @login_required
    @gestor_rh_required
    def alterar_status_ciclo_avaliacao_desempenho(ciclo_id):
        status = request.form.get("status")
        if status not in STATUS_CICLO:
            flash("Situação do ciclo inválida.", "warning")
            return redirect(url_for("main.detalhar_ciclo_avaliacao_desempenho", ciclo_id=ciclo_id))
        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                "UPDATE avaliacao_desempenho_ciclos SET status=%s WHERE id=%s",
                (status, ciclo_id),
            )
            conn.commit()
            flash("Situação do ciclo atualizada.", "success")
        finally:
            cursor.close()
            conn.close()
        return redirect(url_for("main.detalhar_ciclo_avaliacao_desempenho", ciclo_id=ciclo_id))

    @blueprint.route("/recursos_humanos/minhas_avaliacoes_desempenho")
    @login_required
    def minhas_avaliacoes_desempenho():
        filtros = {
            "status": (request.args.get("status") or "").strip(),
            "ciclo_id": request.args.get("ciclo_id", type=int),
            "colaborador": (request.args.get("colaborador") or "").strip(),
            "sort": request.args.get("sort", "prazo"),
            "order": request.args.get("order", "asc"),
        }
        colunas_ordenacao = {
            "ciclo": "c.nome",
            "colaborador": "avaliado.nome",
            "periodo": "c.periodo_inicio",
            "prazo": "c.prazo",
            "status": "av.status",
        }
        filtros["sort"] = filtros["sort"] if filtros["sort"] in colunas_ordenacao else "prazo"
        filtros["order"] = filtros["order"] if filtros["order"] in {"asc", "desc"} else "asc"
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT 1 FROM avaliacoes_desempenho WHERE avaliador_id=%s LIMIT 1",
                (session["usuario_id"],),
            )
            if not cursor.fetchone():
                flash("Não existem avaliações atribuídas ao seu usuário.", "warning")
                return redirect(url_for("main.inicio"))
            where = ["av.avaliador_id=%s"]
            params = [session["usuario_id"]]
            if filtros["status"] == "vencida":
                where.append("av.status <> 'concluida' AND c.prazo < CURDATE()")
            elif filtros["status"] in {"pendente", "em_andamento", "concluida"}:
                where.append("av.status=%s")
                params.append(filtros["status"])
            if filtros["ciclo_id"]:
                where.append("av.ciclo_id=%s")
                params.append(filtros["ciclo_id"])
            if filtros["colaborador"]:
                where.append("(avaliado.nome LIKE %s OR avaliado.matricula LIKE %s)")
                termo = f"%{filtros['colaborador']}%"
                params.extend([termo, termo])
            clausula_where = "WHERE " + " AND ".join(where) if where else ""
            cursor.execute(
                f"""
                SELECT av.*, c.nome ciclo_nome, c.prazo, c.periodo_inicio, c.periodo_fim,
                       c.status ciclo_status,
                       avaliado.nome avaliado_nome, avaliado.matricula avaliado_matricula
                  FROM avaliacoes_desempenho av
                  JOIN avaliacao_desempenho_ciclos c ON c.id=av.ciclo_id
                  JOIN usuarios avaliado ON avaliado.id=av.avaliado_id
                 {clausula_where}
                 ORDER BY {colunas_ordenacao[filtros['sort']]} {filtros['order'].upper()},
                          avaliado.nome
                """,
                tuple(params),
            )
            avaliacoes = cursor.fetchall()
            params_ciclos = [session["usuario_id"]]
            filtro_ciclos = "WHERE av.avaliador_id=%s"
            cursor.execute(
                f"""
                SELECT DISTINCT c.id, c.nome, c.periodo_inicio, c.periodo_fim
                  FROM avaliacao_desempenho_ciclos c
                  JOIN avaliacoes_desempenho av ON av.ciclo_id=c.id
                 {filtro_ciclos}
                 ORDER BY c.periodo_inicio DESC, c.nome
                """,
                tuple(params_ciclos),
            )
            ciclos = cursor.fetchall()
            cursor.execute(
                f"""
                SELECT DISTINCT avaliado.id, avaliado.nome, avaliado.matricula
                  FROM avaliacoes_desempenho av
                  JOIN usuarios avaliado ON avaliado.id=av.avaliado_id
                 {filtro_ciclos}
                 ORDER BY avaliado.nome
                """,
                tuple(params_ciclos),
            )
            colaboradores_filtro = cursor.fetchall()
            return render_template(
                "avaliacao_desempenho_minhas.html",
                avaliacoes=avaliacoes,
                ciclos=ciclos,
                colaboradores_filtro=colaboradores_filtro,
                filtros=filtros,
                today=date.today(),
            )
        finally:
            cursor.close()
            conn.close()

    @blueprint.route("/recursos_humanos/avaliacao_desempenho/<int:avaliacao_id>", methods=["GET", "POST"])
    @login_required
    def preencher_avaliacao_desempenho(avaliacao_id):
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        avaliacao = None
        try:
            avaliacao = _obter_avaliacao(cursor, avaliacao_id)
            if not avaliacao:
                flash("Avaliação não encontrada.", "warning")
                return redirect(url_for("main.minhas_avaliacoes_desempenho"))
            pode_acessar = (
                session.get("perfil") == "administrador"
                or (
                    session.get("gestor_rh")
                    and avaliacao["avaliado_centro_custos_id"]
                    == session.get("centro_custos_id")
                )
                or avaliacao["avaliador_id"] == session.get("usuario_id")
            )
            if not pode_acessar:
                flash("Esta avaliação não foi atribuída ao seu usuário.", "danger")
                return redirect(url_for("main.minhas_avaliacoes_desempenho"))

            pode_editar = (
                avaliacao["ciclo_status"] == "aberto"
                and avaliacao["prazo"] >= date.today()
            )

            if request.method == "POST":
                if avaliacao["ciclo_status"] != "aberto":
                    raise ValueError("O ciclo não está aberto para preenchimento.")
                if avaliacao["prazo"] < date.today():
                    raise ValueError("O prazo desta avaliação foi encerrado e ela não pode mais ser alterada.")
                respostas = []
                for codigo, nome, _descricao in CRITERIOS_AVALIACAO_DESEMPENHO:
                    classificacao = request.form.get(f"classificacao_{codigo}") or ""
                    justificativa = (request.form.get(f"justificativa_{codigo}") or "").strip()
                    if classificacao and classificacao not in CLASSIFICACOES_VALIDAS:
                        raise ValueError(f"Classificação inválida em {nome}.")
                    if not classificacao:
                        raise ValueError(f"Avalie o critério {nome}.")
                    if classificacao in CLASSIFICACOES_COM_JUSTIFICATIVA and not justificativa:
                        raise ValueError(f"Informe a justificativa do critério {nome}.")
                    respostas.append((codigo, nome, classificacao, justificativa))

                comentarios_gerais = (
                    request.form.get("comentarios_gerais") or ""
                ).strip()

                for codigo, nome, classificacao, justificativa in respostas:
                    if not classificacao:
                        continue
                    cursor.execute(
                        """
                        INSERT INTO avaliacao_desempenho_respostas
                            (avaliacao_id, criterio_codigo, criterio_nome,
                             classificacao, justificativa)
                        VALUES (%s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            classificacao=VALUES(classificacao),
                            justificativa=VALUES(justificativa),
                            atualizado_em=CURRENT_TIMESTAMP
                        """,
                        (avaliacao_id, codigo, nome, classificacao, justificativa or None),
                    )
                novo_status = "concluida"
                cursor.execute(
                    """
                    UPDATE avaliacoes_desempenho
                       SET status=%s, recomendacao=%s, fundamentacao=%s,
                           iniciado_em=COALESCE(iniciado_em, CURRENT_TIMESTAMP),
                           concluido_em=CASE WHEN %s='concluida' THEN CURRENT_TIMESTAMP ELSE NULL END
                     WHERE id=%s
                    """,
                    (novo_status, None, comentarios_gerais or None, novo_status, avaliacao_id),
                )
                conn.commit()
                flash("Avaliação salva com sucesso.", "success")
                return redirect(url_for("main.minhas_avaliacoes_desempenho"))

            cursor.execute(
                "SELECT * FROM avaliacao_desempenho_respostas WHERE avaliacao_id=%s",
                (avaliacao_id,),
            )
            respostas = {item["criterio_codigo"]: item for item in cursor.fetchall()}
            return render_template(
                "avaliacao_desempenho_formulario.html",
                avaliacao=avaliacao,
                criterios=CRITERIOS_AVALIACAO_DESEMPENHO,
                classificacoes=CLASSIFICACOES_AVALIACAO_DESEMPENHO,
                respostas=respostas,
                pode_editar=pode_editar,
            )
        except ValueError as exc:
            conn.rollback()
            flash(str(exc), "warning")
            if request.method == "POST" and avaliacao:
                respostas = {
                    codigo: {
                        "criterio_codigo": codigo,
                        "classificacao": request.form.get(f"classificacao_{codigo}") or "",
                        "justificativa": (
                            request.form.get(f"justificativa_{codigo}") or ""
                        ).strip(),
                    }
                    for codigo, _nome, _descricao in CRITERIOS_AVALIACAO_DESEMPENHO
                }
                avaliacao = dict(avaliacao)
                avaliacao["fundamentacao"] = (
                    request.form.get("comentarios_gerais") or ""
                ).strip()
                return render_template(
                    "avaliacao_desempenho_formulario.html",
                    avaliacao=avaliacao,
                    criterios=CRITERIOS_AVALIACAO_DESEMPENHO,
                    classificacoes=CLASSIFICACOES_AVALIACAO_DESEMPENHO,
                    respostas=respostas,
                    pode_editar=pode_editar,
                )
            return redirect(url_for("main.preencher_avaliacao_desempenho", avaliacao_id=avaliacao_id))
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            conn.close()
