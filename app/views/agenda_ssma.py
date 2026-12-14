import calendar
import json
import os
from urllib.parse import urlsplit
from calendar import monthrange
from datetime import date, datetime

from flask import (
    current_app, flash, jsonify, redirect, render_template, request, session,
    url_for,
)

from app.decorators import gerenciar_agendamentos_ssma_required, lider_ssma_required, login_required
from app.feature_flags import (
    FEATURE_OBSERVACAO_COMPORTAMENTAL,
    feature_enabled,
)
from app.utils.db import get_db_connection


FLUIG_OBSERVACAO_URL_PADRAO = "https://fluig.tradimaq.com.br/portal/home"


def _url_observacao_comportamental_fluig():
    url = (
        current_app.config.get("FLUIG_OBSERVACAO_COMPORTAMENTAL_URL")
        or os.getenv("FLUIG_OBSERVACAO_COMPORTAMENTAL_URL", "")
        or FLUIG_OBSERVACAO_URL_PADRAO
    ).strip()
    destino = urlsplit(url)
    if destino.scheme not in {"http", "https"} or not destino.netloc:
        current_app.logger.error(
            "FLUIG_OBSERVACAO_COMPORTAMENTAL_URL não configurada ou inválida."
        )
        return FLUIG_OBSERVACAO_URL_PADRAO
    return url


def _consolidar_observacao_fluig(indicadores, resumo_praticas, executadas):
    """Troca a execução da OC pelo total mensal efetivamente importado do Fluig."""
    resumo = next(
        (item for item in resumo_praticas
         if item.get("pratica") == "observacao_comportamental"),
        None,
    )
    if resumo is None:
        return

    programadas = max(
        int(resumo.get("total_programado") or 0)
        - int(resumo.get("total_cancelado") or 0),
        0,
    )
    concluidas_anteriores = int(resumo.get("total_concluido") or 0)
    aderentes_anteriores = int(resumo.get("total_aderente") or 0)
    pendentes_anteriores = int(resumo.get("total_pendente") or 0)
    executadas = max(int(executadas or 0), 0)
    atendidas = min(executadas, programadas)

    resumo.update({
        "total_concluido": executadas,
        "total_aderente": atendidas,
        "total_com_ressalva": 0,
        "total_nao_aderente": 0,
        "total_pendente": max(programadas - atendidas, 0),
        "percentual_aderencia": (
            round(100.0 * atendidas / programadas, 2) if programadas else 0.0
        ),
        "total_excedente": max(executadas - programadas, 0),
        "origem_execucao": "Fluig",
    })

    indicadores["total_concluido"] = max(
        int(indicadores.get("total_concluido") or 0)
        - concluidas_anteriores + executadas,
        0,
    )
    indicadores["total_aderente"] = max(
        int(indicadores.get("total_aderente") or 0)
        - aderentes_anteriores + atendidas,
        0,
    )
    indicadores["total_pendente"] = max(
        int(indicadores.get("total_pendente") or 0)
        - pendentes_anteriores + resumo["total_pendente"],
        0,
    )
    base_aderencia = (
        int(indicadores.get("total_aderente") or 0)
        + int(indicadores.get("total_com_ressalva") or 0)
        + int(indicadores.get("total_nao_aderente") or 0)
    )
    indicadores["percentual_aderencia"] = (
        round(100.0 * indicadores["total_aderente"] / base_aderencia, 2)
        if base_aderencia else 0.0
    )
    base_execucao = max(
        int(indicadores.get("total_programado") or 0)
        - int(indicadores.get("total_cancelado") or 0),
        0,
    )
    indicadores["percentual_execucao"] = (
        round(100.0 * min(indicadores["total_concluido"], base_execucao)
              / base_execucao, 2)
        if base_execucao else 0.0
    )


def _resolver_periodo_aderencia(periodo, mes_referencia=None, data_inicio=None,
                                data_fim=None, hoje=None):
    """Resolve o período do relatório sem alterar suas regras de cálculo."""
    hoje = hoje or date.today()
    periodo = (periodo or 'mes_atual').strip()
    periodos_validos = {
        'mes_atual', 'mes_anterior', 'mes_proximo',
        'mes_ano', 'personalizado'
    }
    if periodo not in periodos_validos:
        raise ValueError('Período informado inválido.')

    if periodo == 'personalizado':
        try:
            inicio = datetime.strptime(
                (data_inicio or '').strip(), '%Y-%m-%d'
            ).date()
            fim = datetime.strptime(
                (data_fim or '').strip(), '%Y-%m-%d'
            ).date()
        except (TypeError, ValueError):
            raise ValueError(
                'Informe as datas inicial e final do período personalizado.'
            )
        if inicio > fim:
            raise ValueError(
                'A data inicial não pode ser posterior à data final.'
            )
        if (inicio.year, inicio.month) != (fim.year, fim.month):
            raise ValueError(
                'O período personalizado deve permanecer dentro do mesmo mês.'
            )
        return inicio, fim, inicio.strftime('%Y-%m')

    if periodo == 'mes_ano':
        try:
            referencia = datetime.strptime(
                (mes_referencia or '').strip(), '%Y-%m'
            ).date()
        except (TypeError, ValueError):
            raise ValueError('Selecione um mês e ano válidos.')
    else:
        deslocamento = {
            'mes_anterior': -1,
            'mes_atual': 0,
            'mes_proximo': 1
        }[periodo]
        indice_mes = hoje.year * 12 + hoje.month - 1 + deslocamento
        referencia = date(indice_mes // 12, indice_mes % 12 + 1, 1)

    inicio = date(referencia.year, referencia.month, 1)
    fim = date(
        referencia.year,
        referencia.month,
        calendar.monthrange(referencia.year, referencia.month)[1]
    )
    return inicio, fim, inicio.strftime('%Y-%m')


def _carregar_desvios_execucao(cursor, registros):
    """Acrescenta aos agendamentos os desvios registrados na prática executada."""
    por_pratica = {
        'hora_seguranca': [],
        'auditoria_padrao': [],
        'ifs': [],
        'checklist_configuravel': []
    }

    for registro in registros:
        registro['desvios_execucao'] = None
        pratica = registro.get('pratica')
        executado_id = registro.get('registro_executado_id')
        if pratica in por_pratica and executado_id:
            por_pratica[pratica].append(executado_id)

    desvios = {}

    def adicionar_desvio(pratica, registro_id, descricao):
        chave = (pratica, registro_id)
        desvios.setdefault(chave, []).append(descricao)

    ids_hs = sorted(set(por_pratica['hora_seguranca']))
    if ids_hs:
        marcadores = ', '.join(['%s'] * len(ids_hs))
        cursor.execute(f"""
            SELECT
                achados.registro_id,
                achados.descricao
            FROM (
                SELECT
                    resposta.id_registro AS registro_id,
                    resposta.id AS achado_id,
                    1 AS origem_ordem,
                    TRIM(resposta.descricao_desvio) AS descricao
                FROM hs_respostas resposta
                WHERE resposta.id_registro IN ({marcadores})
                  AND resposta.resultado = 'NC'
                  AND NULLIF(TRIM(resposta.descricao_desvio), '') IS NOT NULL

                UNION ALL

                SELECT
                    adicional.id_registro AS registro_id,
                    adicional.id AS achado_id,
                    2 AS origem_ordem,
                    TRIM(adicional.descricao_situacao) AS descricao
                FROM hs_registros_adicionais adicional
                WHERE adicional.id_registro IN ({marcadores})
                  AND adicional.tipo = 'desvio'
                  AND NULLIF(TRIM(adicional.descricao_situacao), '') IS NOT NULL
            ) achados
            ORDER BY
                achados.registro_id,
                achados.origem_ordem,
                achados.achado_id
        """, tuple(ids_hs + ids_hs))
        for item in cursor.fetchall() or []:
            adicionar_desvio(
                'hora_seguranca',
                item['registro_id'],
                item['descricao']
            )

    consultas = {
        'auditoria_padrao': (
            'auditoria_padrao_desvios',
            'auditoria_id'
        ),
        'ifs': (
            'ifs_desvios',
            'inspecao_id'
        )
    }

    for pratica, (tabela, coluna_vinculo) in consultas.items():
        ids = sorted(set(por_pratica[pratica]))
        if not ids:
            continue
        marcadores = ', '.join(['%s'] * len(ids))
        cursor.execute(f"""
            SELECT
                {coluna_vinculo} AS registro_id,
                TRIM(desvio_observado) AS descricao
            FROM {tabela}
            WHERE {coluna_vinculo} IN ({marcadores})
              AND NULLIF(TRIM(desvio_observado), '') IS NOT NULL
            ORDER BY {coluna_vinculo}, id
        """, tuple(ids))
        for item in cursor.fetchall() or []:
            adicionar_desvio(
                pratica,
                item['registro_id'],
                item['descricao']
            )

    ids_checklists = sorted(set(por_pratica['checklist_configuravel']))
    if ids_checklists:
        marcadores = ', '.join(['%s'] * len(ids_checklists))
        cursor.execute(f"""
            SELECT id, respostas_json
            FROM checklist_execucoes
            WHERE id IN ({marcadores})
            ORDER BY id
        """, tuple(ids_checklists))
        for execucao in cursor.fetchall() or []:
            respostas = execucao.get('respostas_json') or {}
            if isinstance(respostas, str):
                try:
                    respostas = json.loads(respostas)
                except (TypeError, ValueError):
                    respostas = {}
            for resposta in respostas.values() if isinstance(respostas, dict) else []:
                if not isinstance(resposta, dict):
                    continue
                if resposta.get('value') not in {'nao_conforme', 'nao'}:
                    continue
                descricao = (
                    resposta.get('comment')
                    or resposta.get('evidence')
                    or 'Resposta não conforme'
                )
                adicionar_desvio(
                    'checklist_configuravel',
                    execucao['id'],
                    str(descricao).strip()
                )

    for registro in registros:
        chave = (
            registro.get('pratica'),
            registro.get('registro_executado_id')
        )
        descricoes = desvios.get(chave) or []
        registro['desvios_execucao'] = (
            '; '.join(descricoes)
            if descricoes
            else None
        )


def register_agenda_ssma_routes(blueprint):
    @blueprint.route(
        "/agendamentos_ssma",
        methods=["GET"]
    )
    @blueprint.route(
        "/listar_agendamentos_ssma",
        methods=["GET"]
    )
    @login_required
    @gerenciar_agendamentos_ssma_required
    def listar_agendamentos_ssma():
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        usuario_logado_id = session.get("usuario_id")

        def fechar_conexao():
            try:
                cursor.close()
            except Exception:
                pass

            try:
                conn.close()
            except Exception:
                pass

        if not usuario_logado_id:
            fechar_conexao()

            flash(
                "Não foi possível identificar o usuário logado.",
                "danger"
            )

            return redirect(
                url_for("main.login")
            )

        cursor.execute("""
            SELECT
                id,
                perfil,
                centro_custos_id
            FROM usuarios
            WHERE id = %s
              AND ativo = 1
        """, (usuario_logado_id,))

        usuario_escopo = cursor.fetchone()

        if not usuario_escopo:
            fechar_conexao()

            flash(
                "Não foi possível identificar o escopo do usuário.",
                "danger"
            )

            return redirect(
                url_for("main.dashboard")
            )

        perfil = (
            usuario_escopo.get("perfil")
            or ""
        ).strip().lower()

        centro_custos_id_logado = (
            usuario_escopo.get("centro_custos_id")
        )

        possui_escopo_global = perfil in {
            "administrador",
            "avancado"
        }

        if (
            not possui_escopo_global
            and not centro_custos_id_logado
        ):
            fechar_conexao()

            flash(
                "Usuário sem centro de custos vinculado. "
                "Contate o administrador.",
                "danger"
            )

            return redirect(
                url_for("main.dashboard")
            )

        if request.args.get("limpar"):
            fechar_conexao()

            return redirect(
                url_for("main.listar_agendamentos_ssma")
            )

        lider_id = (
            request.args.get("lider_id")
            or ""
        ).strip()

        mes = (
            request.args.get("mes")
            or ""
        ).strip()

        pratica = (
            request.args.get("pratica")
            or ""
        ).strip()

        sort = (
            request.args.get("sort")
            or "data"
        ).strip()

        order = (
            request.args.get("order")
            or "desc"
        ).strip().lower()

        praticas_validas = {
            "hora_seguranca",
            "auditoria_padrao",
            "ifs",
            "checklist_configuravel",
        }

        if feature_enabled(FEATURE_OBSERVACAO_COMPORTAMENTAL):
            praticas_validas.add("observacao_comportamental")

        if pratica not in praticas_validas:
            pratica = ""

        colunas_ordenacao = {
            "id": "ag.id",
            "lider": "lider.nome",
            "data": "ag.data_programada",
            "pratica": "ag.pratica"
        }

        coluna_order_by = colunas_ordenacao.get(
            sort,
            "ag.data_programada"
        )

        if sort not in colunas_ordenacao:
            sort = "data"

        direcao_order_by = (
            "ASC"
            if order == "asc"
            else "DESC"
        )

        order = (
            "asc"
            if direcao_order_by == "ASC"
            else "desc"
        )

        primeiro_dia = None
        proximo_mes = None

        if mes:
            try:
                data_mes = datetime.strptime(
                    mes,
                    "%Y-%m"
                )

                primeiro_dia = datetime(
                    data_mes.year,
                    data_mes.month,
                    1
                ).strftime("%Y-%m-%d")

                if data_mes.month == 12:
                    proximo_mes = datetime(
                        data_mes.year + 1,
                        1,
                        1
                    ).strftime("%Y-%m-%d")
                else:
                    proximo_mes = datetime(
                        data_mes.year,
                        data_mes.month + 1,
                        1
                    ).strftime("%Y-%m-%d")

            except ValueError:
                mes = ""
                primeiro_dia = None
                proximo_mes = None

        page = request.args.get(
            "page",
            1,
            type=int
        )

        if page < 1:
            page = 1

        per_page = 30
        offset = (page - 1) * per_page

        from_where = """
            FROM agendamentos_ssma ag

            JOIN usuarios lider
                ON lider.id = ag.lider_id

            LEFT JOIN checklist_modelos checklist
                ON checklist.id = ag.checklist_modelo_id

            WHERE 1 = 1
        """

        params = []

        if not possui_escopo_global:
            from_where += """
                AND lider.centro_custos_id = %s
            """

            params.append(
                centro_custos_id_logado
            )

        if lider_id:
            from_where += """
                AND ag.lider_id = %s
            """

            params.append(
                lider_id
            )

        if primeiro_dia and proximo_mes:
            from_where += """
                AND ag.data_programada >= %s
                AND ag.data_programada < %s
            """

            params.extend([
                primeiro_dia,
                proximo_mes
            ])

        if pratica:
            from_where += """
                AND ag.pratica = %s
            """

            params.append(
                pratica
            )

        count_query = f"""
            SELECT
                COUNT(*) AS total
            {from_where}
        """

        cursor.execute(
            count_query,
            params
        )

        total_registros = (
            cursor.fetchone().get("total")
            or 0
        )

        total_paginas = (
            total_registros + per_page - 1
        ) // per_page

        if (
            total_paginas > 0
            and page > total_paginas
        ):
            page = total_paginas
            offset = (page - 1) * per_page

        query = f"""
            SELECT
                ag.id,
                ag.lider_id,
                ag.data_programada,
                ag.pratica,
                checklist.nome AS nome_checklist,
                lider.nome AS nome_lider

            {from_where}

            ORDER BY
                {coluna_order_by} {direcao_order_by},
                ag.id DESC

            LIMIT %s
            OFFSET %s
        """

        cursor.execute(
            query,
            params + [
                per_page,
                offset
            ]
        )

        agendamentos = cursor.fetchall()

        if possui_escopo_global:
            cursor.execute("""
                SELECT
                    id,
                    nome,
                    matricula
                FROM usuarios
                WHERE ativo = 1
                  AND tem_acesso_sistema = 1
                  AND pode_ser_lider_ssma = 1
                ORDER BY nome
            """)
        else:
            cursor.execute("""
                SELECT
                    id,
                    nome,
                    matricula
                FROM usuarios
                WHERE ativo = 1
                  AND tem_acesso_sistema = 1
                  AND pode_ser_lider_ssma = 1
                  AND centro_custos_id = %s
                ORDER BY nome
            """, (
                centro_custos_id_logado,
            ))

        lideres = cursor.fetchall()

        fechar_conexao()

        filtros = {
            "lider_id": lider_id,
            "mes": mes,
            "pratica": pratica,
            "sort": sort,
            "order": order
        }

        return render_template(
            "agendamentos_ssma.html",
            agendamentos=agendamentos,
            lideres=lideres,
            filtros=filtros,
            page=page,
            per_page=per_page,
            total_registros=total_registros,
            total_paginas=total_paginas
        )

    @blueprint.route(
        "/novo_agendamento_ssma",
        methods=["GET", "POST"]
    )
    @login_required
    @gerenciar_agendamentos_ssma_required
    def novo_agendamento_ssma():
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        usuario_logado_id = session.get("usuario_id")

        # =====================================================
        # FUNÇÕES AUXILIARES
        # =====================================================

        def fechar_conexao():
            try:
                cursor.close()
            except Exception:
                pass

            try:
                conn.close()
            except Exception:
                pass

        def redirecionar_cronograma(
            mes_selecionado="",
            lider_id=""
        ):
            if mes_selecionado and lider_id:
                return redirect(
                    url_for(
                        "main.novo_agendamento_ssma",
                        mes=mes_selecionado,
                        lider_id=lider_id
                    )
                )

            return redirect(
                url_for("main.novo_agendamento_ssma")
            )

        def buscar_usuario_escopo():
            cursor.execute("""
                SELECT
                    id,
                    perfil,
                    centro_custos_id
                FROM usuarios
                WHERE id = %s
                  AND ativo = 1
            """, (usuario_logado_id,))

            return cursor.fetchone()

        def buscar_lider(
            lider_id,
            possui_escopo_global,
            centro_custos_id
        ):
            if possui_escopo_global:
                cursor.execute("""
                    SELECT
                        id,
                        nome,
                        matricula,
                        centro_custos_id
                    FROM usuarios
                    WHERE id = %s
                      AND ativo = 1
                      AND tem_acesso_sistema = 1
                      AND pode_ser_lider_ssma = 1
                """, (lider_id,))

            else:
                cursor.execute("""
                    SELECT
                        id,
                        nome,
                        matricula,
                        centro_custos_id
                    FROM usuarios
                    WHERE id = %s
                      AND ativo = 1
                      AND tem_acesso_sistema = 1
                      AND pode_ser_lider_ssma = 1
                      AND centro_custos_id = %s
                """, (
                    lider_id,
                    centro_custos_id
                ))

            return cursor.fetchone()

        def buscar_colaborador(
            colaborador_id,
            possui_escopo_global,
            centro_custos_id
        ):
            if possui_escopo_global:
                cursor.execute("""
                    SELECT
                        id,
                        nome,
                        matricula,
                        centro_custos_id
                    FROM usuarios
                    WHERE id = %s
                      AND ativo = 1
                """, (colaborador_id,))

            else:
                cursor.execute("""
                    SELECT
                        id,
                        nome,
                        matricula,
                        centro_custos_id
                    FROM usuarios
                    WHERE id = %s
                      AND ativo = 1
                      AND centro_custos_id = %s
                """, (
                    colaborador_id,
                    centro_custos_id
                ))

            return cursor.fetchone()

        def buscar_agendamento_para_edicao(
            agendamento_id,
            possui_escopo_global,
            centro_custos_id
        ):
            query = """
                SELECT
                    ag.id,
                    ag.lider_id,
                    ag.status,
                    ag.registro_executado_id,
                    lider.centro_custos_id
                FROM agendamentos_ssma ag
                JOIN usuarios lider
                    ON lider.id = ag.lider_id
                WHERE ag.id = %s
            """

            params = [agendamento_id]

            if not possui_escopo_global:
                query += """
                    AND lider.centro_custos_id = %s
                """

                params.append(
                    centro_custos_id
                )

            cursor.execute(
                query,
                params
            )

            return cursor.fetchone()

        def validar_tema(tema_id):
            if not tema_id:
                return True

            cursor.execute("""
                SELECT id
                FROM hs_temas
                WHERE id = %s
                  AND status = 1
            """, (tema_id,))

            return cursor.fetchone() is not None

        def validar_procedimento(procedimento_id):
            if not procedimento_id:
                return True

            cursor.execute("""
                SELECT id
                FROM procedimentos
                WHERE id = %s
                  AND ativo = 1
            """, (procedimento_id,))

            return cursor.fetchone() is not None

        def buscar_checklist_agendavel(checklist_id, centro_custos_id_lider):
            if not checklist_id:
                return None

            cursor.execute("""
                SELECT cm.id, cm.nome
                  FROM checklist_modelos cm
                 WHERE cm.id = %s
                   AND cm.ativo = 1
                   AND cm.status = 'publicado'
                   AND cm.disponivel_agendamento = 1
                   AND (
                        cm.abrangencia = 'global'
                        OR EXISTS (
                            SELECT 1
                              FROM checklist_modelos_centros cmc
                             WHERE cmc.checklist_id = cm.id
                               AND cmc.centro_custos_id = %s
                        )
                   )
                 LIMIT 1
            """, (checklist_id, centro_custos_id_lider))

            return cursor.fetchone()

        def validar_mes_e_data(
            mes_selecionado,
            data_programada
        ):
            try:
                data_mes = datetime.strptime(
                    mes_selecionado,
                    "%Y-%m"
                )

                data_agendamento = datetime.strptime(
                    data_programada,
                    "%Y-%m-%d"
                )

            except ValueError:
                return (
                    None,
                    "O mês ou a data programada é inválida."
                )

            if (
                data_agendamento.year != data_mes.year
                or data_agendamento.month != data_mes.month
            ):
                return (
                    None,
                    "A data da prática deve pertencer ao mês "
                    "selecionado no cronograma."
                )

            return data_mes, None

        def aplicar_regras_pratica(
            pratica,
            tema_id,
            colaborador_id,
            procedimento_id,
            checklist_modelo_id
        ):
            praticas_validas = {
                "hora_seguranca",
                "auditoria_padrao",
                "ifs",
                "checklist_configuravel",
            }

            if feature_enabled(FEATURE_OBSERVACAO_COMPORTAMENTAL):
                praticas_validas.add("observacao_comportamental")

            if pratica not in praticas_validas:
                return (
                    None,
                    None,
                    None,
                    None,
                    "Selecione uma prática válida."
                )

            if pratica == "hora_seguranca":
                if not tema_id:
                    return (
                        None,
                        None,
                        None,
                        None,
                        "Selecione o tema da Hora de Segurança."
                    )

                procedimento_id = None

            elif pratica == "auditoria_padrao":
                tema_id = None

                if not procedimento_id:
                    return (
                        None,
                        None,
                        None,
                        None,
                        "Selecione o procedimento da Auditoria "
                        "de Padrão."
                    )

            elif pratica in {
                "ifs",
                "observacao_comportamental",
                "checklist_configuravel"
            }:
                tema_id = None
                colaborador_id = None
                procedimento_id = None

            if pratica != "checklist_configuravel":
                checklist_modelo_id = None

            if pratica == "checklist_configuravel" and not checklist_modelo_id:
                return (
                    None,
                    None,
                    None,
                    None,
                    "Selecione o checklist configurável."
                )

            return (
                tema_id,
                colaborador_id,
                procedimento_id,
                checklist_modelo_id,
                None
            )

        def carregar_listas(
            possui_escopo_global,
            centro_custos_id
        ):
            if possui_escopo_global:
                cursor.execute("""
                    SELECT
                        id,
                        nome,
                        matricula,
                        centro_custos_id
                    FROM usuarios
                    WHERE ativo = 1
                      AND tem_acesso_sistema = 1
                      AND pode_ser_lider_ssma = 1
                    ORDER BY nome
                """)

            else:
                cursor.execute("""
                    SELECT
                        id,
                        nome,
                        matricula,
                        centro_custos_id
                    FROM usuarios
                    WHERE ativo = 1
                      AND tem_acesso_sistema = 1
                      AND pode_ser_lider_ssma = 1
                      AND centro_custos_id = %s
                    ORDER BY nome
                """, (centro_custos_id,))

            lideres = cursor.fetchall()

            if possui_escopo_global:
                cursor.execute("""
                    SELECT
                        id,
                        nome,
                        matricula,
                        centro_custos_id
                    FROM usuarios
                    WHERE ativo = 1
                    ORDER BY nome
                """)

            else:
                cursor.execute("""
                    SELECT
                        id,
                        nome,
                        matricula,
                        centro_custos_id
                    FROM usuarios
                    WHERE ativo = 1
                      AND centro_custos_id = %s
                    ORDER BY nome
                """, (centro_custos_id,))

            colaboradores = cursor.fetchall()

            cursor.execute("""
                SELECT
                    p.id,
                    p.numero_documento,
                    p.titulo,
                    td.sigla
                FROM procedimentos p
                JOIN tipos_documento td
                    ON td.id = p.tipo_documento_id
                WHERE p.ativo = 1
                ORDER BY
                    td.sigla,
                    p.numero_documento,
                    p.titulo
            """)

            procedimentos = cursor.fetchall()

            cursor.execute("""
                SELECT
                    id,
                    nome
                FROM hs_temas
                WHERE status = 1
                ORDER BY nome
            """)

            temas = cursor.fetchall()

            query_checklists = """
                SELECT DISTINCT cm.id, cm.nome
                  FROM checklist_modelos cm
             LEFT JOIN checklist_modelos_centros cmc
                    ON cmc.checklist_id = cm.id
                 WHERE cm.ativo = 1
                   AND cm.status = 'publicado'
                   AND cm.disponivel_agendamento = 1
            """
            params_checklists = []

            if not possui_escopo_global:
                query_checklists += """
                   AND (
                        cm.abrangencia = 'global'
                        OR cmc.centro_custos_id = %s
                   )
                """
                params_checklists.append(centro_custos_id)

            query_checklists += " ORDER BY cm.nome"
            cursor.execute(query_checklists, params_checklists)

            checklists = cursor.fetchall()

            return (
                lideres,
                colaboradores,
                procedimentos,
                temas,
                checklists
            )

        def buscar_agendamentos_mes(
            lider_id,
            primeiro_dia_mes,
            ultimo_dia_mes
        ):
            cursor.execute("""
                SELECT
                    ag.id,
                    ag.pratica,
                    ag.lider_id,
                    ag.data_programada,
                    ag.tema_id,
                    ag.colaborador_previsto_id,
                    ag.procedimento_id,
                    ag.checklist_modelo_id,
                    ag.observacao,
                    ag.status,

                    tema.nome AS nome_tema,

                    colaborador.nome
                        AS nome_colaborador_previsto,

                    colaborador.matricula
                        AS matricula_colaborador_previsto,

                    CONCAT(
                        td.sigla,
                        ' ',
                        p.numero_documento,
                        ' - ',
                        p.titulo
                    ) AS nome_procedimento,

                    checklist.nome AS nome_checklist

                FROM agendamentos_ssma ag

                LEFT JOIN hs_temas tema
                    ON tema.id = ag.tema_id

                LEFT JOIN usuarios colaborador
                    ON colaborador.id =
                       ag.colaborador_previsto_id

                LEFT JOIN procedimentos p
                    ON p.id = ag.procedimento_id

                LEFT JOIN tipos_documento td
                    ON td.id = p.tipo_documento_id

                LEFT JOIN checklist_modelos checklist
                    ON checklist.id = ag.checklist_modelo_id

                WHERE ag.lider_id = %s
                  AND ag.data_programada >= %s
                  AND ag.data_programada <= %s

                ORDER BY
                    ag.data_programada ASC,
                    ag.id ASC
            """, (
                lider_id,
                primeiro_dia_mes,
                ultimo_dia_mes
            ))

            return cursor.fetchall()

        def montar_calendario(
            data_mes,
            agendamentos
        ):
            agendamentos_por_data = {}

            for agendamento in agendamentos:
                data_chave = agendamento.get(
                    "data_programada"
                )

                if hasattr(
                    data_chave,
                    "isoformat"
                ):
                    data_chave = (
                        data_chave.isoformat()
                    )
                else:
                    data_chave = str(
                        data_chave or ""
                    )

                agendamentos_por_data.setdefault(
                    data_chave,
                    []
                ).append(
                    agendamento
                )

            calendario_objeto = calendar.Calendar(
                firstweekday=calendar.MONDAY
            )

            semanas_do_mes = (
                calendario_objeto.monthdatescalendar(
                    data_mes.year,
                    data_mes.month
                )
            )

            calendario_semanas = []

            for semana in semanas_do_mes:
                dias_semana = []

                for data_dia in semana:
                    data_iso = data_dia.isoformat()

                    dias_semana.append({
                        "numero": data_dia.day,
                        "data": data_iso,
                        "no_mes": (
                            data_dia.year
                            == data_mes.year
                            and data_dia.month
                            == data_mes.month
                        ),
                        "agendamentos": (
                            agendamentos_por_data.get(
                                data_iso,
                                []
                            )
                        )
                    })

                calendario_semanas.append(
                    dias_semana
                )

            return calendario_semanas

        # =====================================================
        # VALIDAR USUÁRIO LOGADO
        # =====================================================

        if not usuario_logado_id:
            fechar_conexao()

            flash(
                "Não foi possível identificar o usuário logado.",
                "danger"
            )

            return redirect(
                url_for("main.login")
            )

        usuario_escopo = buscar_usuario_escopo()

        if not usuario_escopo:
            fechar_conexao()

            flash(
                "Não foi possível identificar o escopo do usuário.",
                "danger"
            )

            return redirect(
                url_for("main.dashboard")
            )

        perfil_banco = (
            usuario_escopo.get("perfil")
            or ""
        ).strip().lower()

        centro_custos_id_logado = (
            usuario_escopo.get(
                "centro_custos_id"
            )
        )

        possui_escopo_global = (
            perfil_banco
            in {
                "administrador",
                "avancado"
            }
        )

        if (
            not possui_escopo_global
            and not centro_custos_id_logado
        ):
            fechar_conexao()

            flash(
                "Usuário sem centro de custos vinculado. "
                "Contate o administrador.",
                "danger"
            )

            return redirect(
                url_for("main.dashboard")
            )

        # =====================================================
        # IDENTIFICAR MÊS E LÍDER
        # =====================================================

        origem_dados = (
            request.form
            if request.method == "POST"
            else request.args
        )

        mes_selecionado = (
            origem_dados.get("mes")
            or ""
        ).strip()

        lider_id = (
            origem_dados.get("lider_id")
            or ""
        ).strip()

        # =====================================================
        # POST: INCLUSÃO OU EDIÇÃO
        # =====================================================

        if request.method == "POST":
            agendamento_id = (
                request.form.get(
                    "agendamento_id"
                )
                or ""
            ).strip() or None

            pratica = (
                request.form.get("pratica")
                or ""
            ).strip()

            data_programada = (
                request.form.get(
                    "data_programada"
                )
                or ""
            ).strip()

            tema_id = (
                request.form.get("tema_id")
                or None
            )

            colaborador_previsto_id = (
                request.form.get(
                    "colaborador_previsto_id"
                )
                or None
            )

            procedimento_id = (
                request.form.get(
                    "procedimento_id"
                )
                or None
            )

            checklist_modelo_id = (
                request.form.get("checklist_modelo_id")
                or None
            )

            if pratica.startswith("checklist_configuravel:"):
                _, checklist_id_pratica = pratica.split(":", 1)
                pratica = "checklist_configuravel"
                checklist_modelo_id = checklist_id_pratica.strip() or None

            observacao = (
                request.form.get("observacao")
                or ""
            ).strip() or None

            if not mes_selecionado:
                flash(
                    "Selecione o mês do cronograma.",
                    "danger"
                )

                fechar_conexao()

                return redirecionar_cronograma(
                    mes_selecionado,
                    lider_id
                )

            if not lider_id:
                flash(
                    "Selecione o líder responsável.",
                    "danger"
                )

                fechar_conexao()

                return redirecionar_cronograma(
                    mes_selecionado,
                    lider_id
                )

            if not data_programada:
                flash(
                    "Informe a data programada.",
                    "danger"
                )

                fechar_conexao()

                return redirecionar_cronograma(
                    mes_selecionado,
                    lider_id
                )

            _, erro_data = validar_mes_e_data(
                mes_selecionado,
                data_programada
            )

            if erro_data:
                flash(
                    erro_data,
                    "warning"
                )

                fechar_conexao()

                return redirecionar_cronograma(
                    mes_selecionado,
                    lider_id
                )

            (
                tema_id,
                colaborador_previsto_id,
                procedimento_id,
                checklist_modelo_id,
                erro_pratica
            ) = aplicar_regras_pratica(
                pratica,
                tema_id,
                colaborador_previsto_id,
                procedimento_id,
                checklist_modelo_id
            )

            if erro_pratica:
                flash(
                    erro_pratica,
                    "warning"
                )

                fechar_conexao()

                return redirecionar_cronograma(
                    mes_selecionado,
                    lider_id
                )

            try:
                lider = buscar_lider(
                    lider_id,
                    possui_escopo_global,
                    centro_custos_id_logado
                )

                if not lider:
                    flash(
                        "O líder selecionado não pertence ao "
                        "seu centro de custos ou não está "
                        "habilitado.",
                        "warning"
                    )

                    fechar_conexao()

                    return redirecionar_cronograma(
                        mes_selecionado,
                        lider_id
                    )

                if not validar_tema(tema_id):
                    flash(
                        "O tema selecionado não foi encontrado "
                        "ou está desabilitado.",
                        "warning"
                    )

                    fechar_conexao()

                    return redirecionar_cronograma(
                        mes_selecionado,
                        lider_id
                    )

                if colaborador_previsto_id:
                    colaborador = buscar_colaborador(
                        colaborador_previsto_id,
                        possui_escopo_global,
                        centro_custos_id_logado
                    )

                    if not colaborador:
                        flash(
                            "O colaborador selecionado não "
                            "pertence ao seu centro de custos "
                            "ou está inativo.",
                            "warning"
                        )

                        fechar_conexao()

                        return redirecionar_cronograma(
                            mes_selecionado,
                            lider_id
                        )

                if not validar_procedimento(
                    procedimento_id
                ):
                    flash(
                        "O procedimento selecionado não foi "
                        "encontrado ou está inativo.",
                        "warning"
                    )

                    fechar_conexao()

                    return redirecionar_cronograma(
                        mes_selecionado,
                        lider_id
                    )

                if checklist_modelo_id:
                    checklist_agendavel = buscar_checklist_agendavel(
                        checklist_modelo_id,
                        lider.get("centro_custos_id")
                    )

                    if not checklist_agendavel:
                        flash(
                            "O checklist selecionado não está publicado, ativo "
                            "ou disponível para o centro de custos do líder.",
                            "warning"
                        )

                        fechar_conexao()

                        return redirecionar_cronograma(
                            mes_selecionado,
                            lider_id
                        )

                # ---------------------------------------------
                # UPDATE
                # ---------------------------------------------

                if agendamento_id:
                    agendamento_existente = (
                        buscar_agendamento_para_edicao(
                            agendamento_id,
                            possui_escopo_global,
                            centro_custos_id_logado
                        )
                    )

                    if not agendamento_existente:
                        flash(
                            "Agendamento não encontrado ou "
                            "fora do seu escopo de acesso.",
                            "warning"
                        )

                        fechar_conexao()

                        return redirecionar_cronograma(
                            mes_selecionado,
                            lider_id
                        )

                    if agendamento_existente.get(
                        "registro_executado_id"
                    ):
                        flash(
                            "Não é possível editar um "
                            "agendamento que já possui uma "
                            "prática executada.",
                            "warning"
                        )

                        fechar_conexao()

                        return redirecionar_cronograma(
                            mes_selecionado,
                            lider_id
                        )

                    if (
                        agendamento_existente.get(
                            "status"
                        )
                        != "agendada"
                    ):
                        flash(
                            "Somente agendamentos com status "
                            "'Agendada' podem ser editados.",
                            "warning"
                        )

                        fechar_conexao()

                        return redirecionar_cronograma(
                            mes_selecionado,
                            lider_id
                        )

                    cursor.execute("""
                        UPDATE agendamentos_ssma
                        SET pratica = %s,
                            lider_id = %s,
                            data_programada = %s,
                            tema_id = %s,
                            colaborador_previsto_id = %s,
                            procedimento_id = %s,
                            checklist_modelo_id = %s,
                            observacao = %s,
                            atualizado_em = NOW()
                        WHERE id = %s
                    """, (
                        pratica,
                        lider_id,
                        data_programada,
                        tema_id,
                        colaborador_previsto_id,
                        procedimento_id,
                        checklist_modelo_id,
                        observacao,
                        agendamento_id
                    ))

                    mensagem_sucesso = (
                        "Agendamento atualizado com sucesso!"
                    )

                # ---------------------------------------------
                # INSERT
                # ---------------------------------------------

                else:
                    cursor.execute("""
                        INSERT INTO agendamentos_ssma (
                            pratica,
                            lider_id,
                            data_programada,
                            tema_id,
                            colaborador_previsto_id,
                            procedimento_id,
                            checklist_modelo_id,
                            observacao,
                            status,
                            criado_por,
                            criado_em,
                            houve_alteracao
                        )
                        VALUES (
                            %s,
                            %s,
                            %s,
                            %s,
                            %s,
                            %s,
                            %s,
                            %s,
                            'agendada',
                            %s,
                            NOW(),
                            0
                        )
                    """, (
                        pratica,
                        lider_id,
                        data_programada,
                        tema_id,
                        colaborador_previsto_id,
                        procedimento_id,
                        checklist_modelo_id,
                        observacao,
                        usuario_logado_id
                    ))

                    mensagem_sucesso = (
                        "Prática adicionada ao cronograma!"
                    )

                conn.commit()

                flash(
                    mensagem_sucesso,
                    "success"
                )

            except Exception as e:
                conn.rollback()

                flash(
                    f"Erro ao salvar agendamento: {e}",
                    "danger"
                )

            finally:
                fechar_conexao()

            return redirecionar_cronograma(
                mes_selecionado,
                lider_id
            )

        # =====================================================
        # GET: CARREGAR LISTAS E CALENDÁRIO
        # =====================================================

        try:
            (
                lideres,
                colaboradores,
                procedimentos,
                temas,
                checklists
            ) = carregar_listas(
                possui_escopo_global,
                centro_custos_id_logado
            )

            lider_selecionado = None
            agendamentos = []

            mes_exibicao = None
            primeiro_dia_mes = None
            ultimo_dia_mes = None

            calendario_semanas = []

            if mes_selecionado and lider_id:
                try:
                    data_mes = datetime.strptime(
                        mes_selecionado,
                        "%Y-%m"
                    )

                except ValueError:
                    flash(
                        "Selecione um mês válido.",
                        "warning"
                    )

                    mes_selecionado = ""
                    lider_id = ""
                    data_mes = None

                if data_mes:
                    quantidade_dias = monthrange(
                        data_mes.year,
                        data_mes.month
                    )[1]

                    primeiro_dia_mes = (
                        f"{data_mes.year:04d}-"
                        f"{data_mes.month:02d}-01"
                    )

                    ultimo_dia_mes = (
                        f"{data_mes.year:04d}-"
                        f"{data_mes.month:02d}-"
                        f"{quantidade_dias:02d}"
                    )

                    meses_pt_br = [
                        "",
                        "Janeiro",
                        "Fevereiro",
                        "Março",
                        "Abril",
                        "Maio",
                        "Junho",
                        "Julho",
                        "Agosto",
                        "Setembro",
                        "Outubro",
                        "Novembro",
                        "Dezembro"
                    ]

                    mes_exibicao = (
                        f"{meses_pt_br[data_mes.month]} "
                        f"de {data_mes.year}"
                    )

                    lider_selecionado = buscar_lider(
                        lider_id,
                        possui_escopo_global,
                        centro_custos_id_logado
                    )

                    if not lider_selecionado:
                        flash(
                            "O líder selecionado não pertence "
                            "ao seu centro de custos ou não "
                            "está habilitado.",
                            "warning"
                        )

                        mes_selecionado = ""
                        lider_id = ""

                        mes_exibicao = None
                        primeiro_dia_mes = None
                        ultimo_dia_mes = None

                    else:
                        agendamentos = buscar_agendamentos_mes(
                            lider_id,
                            primeiro_dia_mes,
                            ultimo_dia_mes
                        )

                        calendario_semanas = montar_calendario(
                            data_mes,
                            agendamentos
                        )

        except Exception as e:
            flash(
                f"Erro ao carregar o cronograma: {e}",
                "danger"
            )

            lideres = []
            colaboradores = []
            procedimentos = []
            temas = []
            checklists = []

            lider_selecionado = None
            agendamentos = []

            mes_exibicao = None
            primeiro_dia_mes = None
            ultimo_dia_mes = None
            calendario_semanas = []

        fechar_conexao()

        return render_template(
            "novo_agendamento_ssma.html",
            lideres=lideres,
            colaboradores=colaboradores,
            procedimentos=procedimentos,
            temas=temas,
            checklists=checklists,
            mes_selecionado=mes_selecionado,
            mes_exibicao=mes_exibicao,
            primeiro_dia_mes=primeiro_dia_mes,
            ultimo_dia_mes=ultimo_dia_mes,
            lider_selecionado=lider_selecionado,
            agendamentos=agendamentos,
            calendario_semanas=calendario_semanas
        )

    @blueprint.route(
        "/excluir_agendamento_ssma/<int:id>",
        methods=["POST"]
    )
    @login_required
    @gerenciar_agendamentos_ssma_required
    def excluir_agendamento_ssma(id):
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        mes = (
            request.form.get("mes")
            or ""
        ).strip()

        lider_id = (
            request.form.get("lider_id")
            or ""
        ).strip()

        try:
            cursor.execute("""
                SELECT
                    id,
                    status,
                    registro_executado_id
                FROM agendamentos_ssma
                WHERE id = %s
            """, (id,))

            agendamento = cursor.fetchone()

            if not agendamento:
                flash(
                    "Agendamento não encontrado.",
                    "warning"
                )

            elif agendamento.get("registro_executado_id"):
                flash(
                    "Não é possível excluir um agendamento "
                    "que já possui uma prática executada.",
                    "warning"
                )

            elif agendamento.get("status") not in {
                "agendada",
                "cancelada"
            }:
                flash(
                    "Este agendamento não pode mais ser excluído.",
                    "warning"
                )

            else:
                cursor.execute("""
                    DELETE FROM agendamentos_ssma
                    WHERE id = %s
                """, (id,))

                conn.commit()

                flash(
                    "Agendamento excluído com sucesso!",
                    "success"
                )

        except Exception as e:
            conn.rollback()

            flash(
                f"Erro ao excluir agendamento: {e}",
                "danger"
            )

        finally:
            cursor.close()
            conn.close()

        if mes and lider_id:
            return redirect(
                url_for(
                    "main.novo_agendamento_ssma",
                    mes=mes,
                    lider_id=lider_id
                )
            )

        return redirect(
            url_for("main.listar_agendamentos_ssma")
        )

    @blueprint.route(
        "/meu_calendario_ssma",
        methods=["GET"]
    )
    @login_required
    def meu_calendario_ssma():
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        usuario_logado_id = session.get("usuario_id")

        # =====================================================
        # FUNÇÃO AUXILIAR PARA FECHAR A CONEXÃO
        # =====================================================

        def fechar_conexao():
            try:
                cursor.close()
            except Exception:
                pass

            try:
                conn.close()
            except Exception:
                pass

        # =====================================================
        # VALIDAR USUÁRIO LOGADO
        # =====================================================

        if not usuario_logado_id:
            fechar_conexao()

            flash(
                "Não foi possível identificar o usuário logado.",
                "danger"
            )

            return redirect(
                url_for("main.login")
            )

        cursor.execute("""
            SELECT
                id,
                nome,
                matricula,
                perfil,
                centro_custos_id,
                pode_ser_lider_ssma,
                EXISTS(
                    SELECT 1
                      FROM avaliacoes_desempenho av
                     WHERE av.avaliador_id = usuarios.id
                ) AS tem_avaliacoes_desempenho
            FROM usuarios
            WHERE id = %s
              AND ativo = 1
              AND tem_acesso_sistema = 1
        """, (usuario_logado_id,))

        lider = cursor.fetchone()

        if not lider:
            fechar_conexao()

            flash(
                "Usuário não encontrado ou sem acesso ao sistema.",
                "danger"
            )

            return redirect(
                url_for("main.dashboard")
            )

        if not (
            session.get("perfil") == "administrador"
            or int(lider.get("pode_ser_lider_ssma") or 0)
            or int(lider.get("tem_avaliacoes_desempenho") or 0)
        ):
            fechar_conexao()

            flash(
                "Seu usuário não possui atividades atribuídas no calendário.",
                "warning"
            )

            return redirect(
                url_for("main.dashboard")
            )

        # =====================================================
        # IDENTIFICAR O MÊS
        # =====================================================

        hoje = date.today()

        mes_selecionado = (
            request.args.get("mes")
            or hoje.strftime("%Y-%m")
        ).strip()

        try:
            data_mes = datetime.strptime(
                mes_selecionado,
                "%Y-%m"
            )

        except ValueError:
            flash(
                "O mês informado é inválido. "
                "Foi carregado o mês atual.",
                "warning"
            )

            data_mes = datetime(
                hoje.year,
                hoje.month,
                1
            )

            mes_selecionado = data_mes.strftime(
                "%Y-%m"
            )

        ano = data_mes.year
        mes = data_mes.month

        primeiro_dia_mes = date(
            ano,
            mes,
            1
        )

        quantidade_dias = calendar.monthrange(
            ano,
            mes
        )[1]

        ultimo_dia_mes = date(
            ano,
            mes,
            quantidade_dias
        )

        # =====================================================
        # MÊS ANTERIOR E PRÓXIMO MÊS
        # =====================================================

        if mes == 1:
            mes_anterior = date(
                ano - 1,
                12,
                1
            )
        else:
            mes_anterior = date(
                ano,
                mes - 1,
                1
            )

        if mes == 12:
            proximo_mes_data = date(
                ano + 1,
                1,
                1
            )
        else:
            proximo_mes_data = date(
                ano,
                mes + 1,
                1
            )

        mes_anterior = mes_anterior.strftime(
            "%Y-%m"
        )

        proximo_mes = proximo_mes_data.strftime(
            "%Y-%m"
        )

        meses_pt_br = [
            "",
            "Janeiro",
            "Fevereiro",
            "Março",
            "Abril",
            "Maio",
            "Junho",
            "Julho",
            "Agosto",
            "Setembro",
            "Outubro",
            "Novembro",
            "Dezembro"
        ]

        mes_exibicao = (
            f"{meses_pt_br[mes]} de {ano}"
        )

        # =====================================================
        # BUSCAR AGENDAMENTOS DO PRÓPRIO LÍDER
        # =====================================================

        try:
            cursor.execute("""
                SELECT
                    ag.id,
                    ag.pratica,
                    ag.lider_id,
                    ag.data_programada,
                    ag.tema_id,
                    ag.colaborador_previsto_id,
                    ag.procedimento_id,
                    ag.checklist_modelo_id,
                    ag.observacao,
                    ag.status,
                    ag.registro_executado_id,
                    ag.houve_alteracao,
                    ag.justificativa_alteracao,

                    tema.nome AS nome_tema,

                    colaborador.nome
                        AS nome_colaborador_previsto,

                    colaborador.matricula
                        AS matricula_colaborador_previsto,

                    CONCAT(
                        COALESCE(td.sigla, ''),
                        CASE
                            WHEN td.sigla IS NOT NULL
                            THEN ' '
                            ELSE ''
                        END,
                        COALESCE(p.numero_documento, ''),
                        CASE
                            WHEN p.numero_documento IS NOT NULL
                            THEN ' - '
                            ELSE ''
                        END,
                        COALESCE(p.titulo, '')
                    ) AS nome_procedimento,

                    checklist.nome AS nome_checklist

                FROM agendamentos_ssma ag

                LEFT JOIN hs_temas tema
                    ON tema.id = ag.tema_id

                LEFT JOIN usuarios colaborador
                    ON colaborador.id =
                       ag.colaborador_previsto_id

                LEFT JOIN procedimentos p
                    ON p.id = ag.procedimento_id

                LEFT JOIN tipos_documento td
                    ON td.id = p.tipo_documento_id

                LEFT JOIN checklist_modelos checklist
                    ON checklist.id = ag.checklist_modelo_id

                WHERE ag.lider_id = %s
                  AND ag.data_programada >= %s
                  AND ag.data_programada <= %s

                ORDER BY
                    ag.data_programada ASC,
                    ag.id ASC
            """, (
                usuario_logado_id,
                primeiro_dia_mes,
                ultimo_dia_mes
            ))

            agendamentos = cursor.fetchall()

            cursor.execute(
                """
                SELECT
                    c.id AS ciclo_id,
                    c.nome AS ciclo_nome,
                    c.prazo AS data_programada,
                    c.status AS ciclo_status,
                    COUNT(av.id) AS total_avaliacoes,
                    SUM(CASE WHEN av.status = 'concluida' THEN 1 ELSE 0 END)
                        AS avaliacoes_concluidas
                  FROM avaliacoes_desempenho av
                  JOIN avaliacao_desempenho_ciclos c ON c.id = av.ciclo_id
                 WHERE av.avaliador_id = %s
                   AND c.prazo >= %s
                   AND c.prazo <= %s
                 GROUP BY c.id, c.nome, c.prazo, c.status
                 ORDER BY c.prazo, c.id
                """,
                (usuario_logado_id, primeiro_dia_mes, ultimo_dia_mes),
            )
            atividades_avaliacao = cursor.fetchall()

            for atividade in atividades_avaliacao:
                total = int(atividade.get("total_avaliacoes") or 0)
                concluidas = int(atividade.get("avaliacoes_concluidas") or 0)
                if atividade.get("ciclo_status") == "cancelado":
                    status = "cancelada"
                elif total and concluidas >= total:
                    status = "concluida"
                elif concluidas:
                    status = "em_andamento"
                else:
                    status = "agendada"

                agendamentos.append({
                    "id": None,
                    "pratica": "avaliacao_desempenho",
                    "data_programada": atividade["data_programada"],
                    "status": status,
                    "registro_executado_id": None,
                    "houve_alteracao": 0,
                    "ciclo_id": atividade["ciclo_id"],
                    "ciclo_nome": atividade["ciclo_nome"],
                    "total_avaliacoes": total,
                    "avaliacoes_concluidas": concluidas,
                })

        except Exception as e:
            fechar_conexao()

            flash(
                f"Erro ao carregar os agendamentos: {e}",
                "danger"
            )

            return redirect(
                url_for("main.dashboard")
            )

        # =====================================================
        # VERIFICAR SE A ROTA DE EXECUÇÃO JÁ EXISTE
        # =====================================================

        endpoint_execucao_disponivel = (
            "main.executar_agendamento_ssma"
            in current_app.view_functions
        )

        # =====================================================
        # CALCULAR STATUS VISUAL E RESUMO
        # =====================================================

        resumo = {
            "agendadas": 0,
            "concluidas": 0,
            "vencidas": 0,
            "com_alteracao": 0
        }

        agendamentos_por_data = {}

        for item in agendamentos:
            data_programada = item.get(
                "data_programada"
            )

            status_banco = (
                item.get("status")
                or "agendada"
            ).strip().lower()

            registro_executado_id = item.get(
                "registro_executado_id"
            )

            houve_alteracao = bool(
                int(
                    item.get("houve_alteracao")
                    or 0
                )
            )

            # ---------------------------------------------
            # STATUS VISUAL
            # ---------------------------------------------

            if status_banco == "cancelada":
                status_visual = "cancelada"

            elif (
                registro_executado_id
                or status_banco.startswith("concluida")
            ):
                if (
                    status_banco
                    == "concluida_com_alteracao"
                    or houve_alteracao
                ):
                    status_visual = (
                        "concluida_com_alteracao"
                    )

                elif (
                    status_banco
                    == "concluida_com_atraso"
                ):
                    status_visual = (
                        "concluida_com_atraso"
                    )

                else:
                    status_visual = "concluida"

            elif (
                status_banco == "agendada"
                and data_programada
            ):
                if data_programada < hoje:
                    status_visual = "vencida"

                elif data_programada == hoje:
                    status_visual = "hoje"

                else:
                    status_visual = "agendada"

            elif (
                status_banco == "em_andamento"
                and data_programada
            ):
                if data_programada < hoje:
                    status_visual = "vencida"
                elif data_programada == hoje:
                    status_visual = "hoje"
                else:
                    status_visual = "em_andamento"

            elif status_banco == "vencida":
                status_visual = "vencida"

            else:
                status_visual = status_banco

            item["status_visual"] = status_visual

            # ---------------------------------------------
            # PERMISSÃO VISUAL DE EXECUÇÃO
            # ---------------------------------------------

            item["pode_executar"] = (
                endpoint_execucao_disponivel
                and not registro_executado_id
                and status_visual
                in {
                    "agendada",
                    "hoje",
                    "vencida"
                }
            )

            # ---------------------------------------------
            # RESUMO DO MÊS
            # ---------------------------------------------

            if status_visual in {
                "agendada", "em_andamento",
                "hoje"
            }:
                resumo["agendadas"] += 1

            if status_visual == "vencida":
                resumo["vencidas"] += 1

            if status_visual in {
                "concluida",
                "concluida_com_alteracao",
                "concluida_com_atraso"
            }:
                resumo["concluidas"] += 1

            if (
                houve_alteracao
                or status_visual
                == "concluida_com_alteracao"
            ):
                resumo["com_alteracao"] += 1

            # ---------------------------------------------
            # AGRUPAR POR DATA
            # ---------------------------------------------

            if data_programada:
                data_chave = (
                    data_programada.isoformat()
                    if hasattr(
                        data_programada,
                        "isoformat"
                    )
                    else str(data_programada)
                )

                agendamentos_por_data.setdefault(
                    data_chave,
                    []
                ).append(item)

        # =====================================================
        # MONTAR CALENDÁRIO
        # =====================================================

        calendario_objeto = calendar.Calendar(
            firstweekday=calendar.MONDAY
        )

        semanas_do_mes = (
            calendario_objeto.monthdatescalendar(
                ano,
                mes
            )
        )

        calendario_semanas = []

        for semana in semanas_do_mes:
            dias_semana = []

            for data_dia in semana:
                data_iso = data_dia.isoformat()

                dias_semana.append({
                    "numero": data_dia.day,
                    "data": data_iso,
                    "no_mes": (
                        data_dia.year == ano
                        and data_dia.month == mes
                    ),
                    "hoje": (
                        data_dia == hoje
                    ),
                    "agendamentos": (
                        agendamentos_por_data.get(
                            data_iso,
                            []
                        )
                    )
                })

            calendario_semanas.append(
                dias_semana
            )

        fechar_conexao()

        return render_template(
            "meu_calendario_ssma.html",
            lider=lider,
            mes_selecionado=mes_selecionado,
            mes_exibicao=mes_exibicao,
            mes_anterior=mes_anterior,
            proximo_mes=proximo_mes,
            resumo=resumo,
            calendario_semanas=calendario_semanas,
            fluig_observacao_url=_url_observacao_comportamental_fluig(),
        )

    @blueprint.route(
        "/executar_agendamento_ssma/<int:id>",
        methods=["GET"]
    )
    @login_required
    @lider_ssma_required
    def executar_agendamento_ssma(id):
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        usuario_id = session.get("usuario_id")

        try:
            if not usuario_id:
                flash(
                    "Não foi possível identificar o usuário logado.",
                    "danger"
                )

                return redirect(
                    url_for("main.login")
                )

            cursor.execute("""
                SELECT
                    ag.id,
                    ag.pratica,
                    ag.lider_id,
                    ag.data_programada,
                    ag.tema_id,
                    ag.colaborador_previsto_id,
                    ag.procedimento_id,
                    ag.checklist_modelo_id,
                    ag.status,
                    ag.registro_executado_id
                FROM agendamentos_ssma ag
                WHERE ag.id = %s
                  AND ag.lider_id = %s
            """, (
                id,
                usuario_id
            ))

            agendamento = cursor.fetchone()

            if not agendamento:
                flash(
                    "Agendamento não encontrado ou não pertence ao seu usuário.",
                    "warning"
                )

                return redirect(
                    url_for("main.meu_calendario_ssma")
                )

            data_programada = agendamento.get(
                "data_programada"
            )

            mes_retorno = (
                data_programada.strftime("%Y-%m")
                if (
                    data_programada
                    and hasattr(
                        data_programada,
                        "strftime"
                    )
                )
                else datetime.today().strftime("%Y-%m")
            )

            next_url = url_for(
                "main.meu_calendario_ssma",
                mes=mes_retorno
            )

            if agendamento.get(
                "registro_executado_id"
            ):
                flash(
                    "Esta prática já foi executada.",
                    "warning"
                )

                return redirect(next_url)

            if (
                agendamento.get("status")
                == "cancelada"
            ):
                flash(
                    "Não é possível executar um agendamento cancelado.",
                    "warning"
                )

                return redirect(next_url)

            pratica = (
                agendamento.get("pratica")
                or ""
            ).strip()

            # =================================================
            # HORA DE SEGURANÇA
            # =================================================

            if pratica == "hora_seguranca":
                return redirect(
                    url_for(
                        "main.lancar_hs",
                        agendamento_id=agendamento["id"],
                        id_tema=(
                            agendamento.get(
                                "tema_id"
                            )
                            or ""
                        ),
                        participante_id=(
                            agendamento.get(
                                "colaborador_previsto_id"
                            )
                            or ""
                        ),
                        next=next_url
                    )
                )

            # =================================================
            # AUDITORIA DE PADRÃO
            # =================================================

            if pratica == "auditoria_padrao":
                return redirect(
                    url_for(
                        "main.lancar_ap",
                        agendamento_id=agendamento["id"],
                        auditado_id=(
                            agendamento.get(
                                "colaborador_previsto_id"
                            )
                            or ""
                        ),
                        procedimento_id=(
                            agendamento.get(
                                "procedimento_id"
                            )
                            or ""
                        ),
                        next=next_url
                    )
                )

            # =================================================
            # INSPEÇÃO DE FRENTE DE SERVIÇO
            # =================================================

            if pratica == "ifs":
                return redirect(
                    url_for(
                        "main.lancar_ifs",
                        agendamento_id=agendamento["id"],
                        next=next_url
                    )
                )

            # =================================================
            # OBSERVAÇÃO COMPORTAMENTAL
            # =================================================

            if pratica == "observacao_comportamental":
                if not feature_enabled(FEATURE_OBSERVACAO_COMPORTAMENTAL):
                    flash(
                        "Observação Comportamental está temporariamente indisponível.",
                        "warning"
                    )
                    return redirect(next_url)

                return redirect(_url_observacao_comportamental_fluig())

            # =================================================
            # CHECKLIST CONFIGURÁVEL
            # =================================================

            if pratica == "checklist_configuravel":
                checklist_modelo_id = agendamento.get("checklist_modelo_id")

                if not checklist_modelo_id:
                    flash(
                        "O checklist deste agendamento não foi identificado.",
                        "danger"
                    )
                    return redirect(next_url)

                return redirect(
                    url_for(
                        "main.aplicar_checklist_dinamico",
                        checklist_id=checklist_modelo_id,
                        agendamento_id=agendamento["id"],
                        next=next_url
                    )
                )

            flash(
                "A prática informada no agendamento é inválida.",
                "danger"
            )

            return redirect(next_url)

        except Exception as e:
            flash(
                f"Erro ao abrir a prática agendada: {e}",
                "danger"
            )

            return redirect(
                url_for("main.meu_calendario_ssma")
            )

        finally:
            try:
                cursor.close()
            except Exception:
                pass

            try:
                conn.close()
            except Exception:
                pass

    @blueprint.route(
        "/concluir_agendamento_observacao_fluig/<int:id>",
        methods=["POST"],
    )
    @login_required
    @lider_ssma_required
    def concluir_agendamento_observacao_fluig(id):
        """Registra a conclusão visual do calendário após a abertura do Fluig."""
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT id, data_programada, status
                FROM agendamentos_ssma
                WHERE id = %s
                  AND lider_id = %s
                  AND pratica = 'observacao_comportamental'
                FOR UPDATE
            """, (id, session.get("usuario_id")))
            agendamento = cursor.fetchone()
            if not agendamento:
                return jsonify({"ok": False, "erro": "Agendamento não encontrado."}), 404
            if (agendamento.get("status") or "").strip().lower() == "cancelada":
                return jsonify({"ok": False, "erro": "Agendamento cancelado."}), 409

            data_programada = agendamento.get("data_programada")
            status = (
                "concluida_com_atraso"
                if data_programada and data_programada < date.today()
                else "concluida"
            )
            cursor.execute("""
                UPDATE agendamentos_ssma
                SET status = %s,
                    atualizado_em = NOW()
                WHERE id = %s
                  AND lider_id = %s
                  AND pratica = 'observacao_comportamental'
                  AND status <> 'cancelada'
            """, (status, id, session.get("usuario_id")))
            conn.commit()
            return jsonify({"ok": True, "status": status})
        except Exception:
            conn.rollback()
            current_app.logger.exception(
                "Erro ao concluir agendamento de Observação Comportamental %s", id
            )
            return jsonify({
                "ok": False,
                "erro": "Não foi possível atualizar o calendário.",
            }), 500
        finally:
            cursor.close()
            conn.close()

    @blueprint.route(
        '/relatorio_aderencia_ssma',
        methods=['GET']
    )

    @login_required
    @gerenciar_agendamentos_ssma_required
    def relatorio_aderencia_ssma():

        conn = None
        cursor = None

        usuario_id = session.get('usuario_id')
        centro_custo_usuario_id = session.get(
            'centro_custos_id'
        )

        if not usuario_id:
            flash(
                'Usuário logado não encontrado.',
                'danger'
            )
            return redirect(
                url_for('main.login')
            )

        if not centro_custo_usuario_id:
            flash(
                'Não foi possível identificar o centro de custo do usuário.',
                'danger'
            )
            return redirect(
                url_for('main.dashboard')
            )

        # =========================================================
        # FILTROS
        # =========================================================

        hoje = datetime.today()

        nomes_meses = (
            'Janeiro', 'Fevereiro', 'Março', 'Abril',
            'Maio', 'Junho', 'Julho', 'Agosto',
            'Setembro', 'Outubro', 'Novembro', 'Dezembro'
        )
        opcoes_periodo = []
        for valor, prefixo in (
            ('mes_atual', 'Este mês'),
            ('mes_anterior', 'Mês anterior'),
            ('mes_proximo', 'Próximo mês')
        ):
            inicio_opcao, _, _ = _resolver_periodo_aderencia(
                valor, hoje=hoje.date()
            )
            opcoes_periodo.append({
                'valor': valor,
                'rotulo': (
                    f'{prefixo} — {nomes_meses[inicio_opcao.month - 1]}/'
                    f'{inicio_opcao.year}'
                )
            })

        mes_legado = (request.args.get('mes') or '').strip()
        periodo_selecionado = (
            request.args.get('periodo')
            or ('mes_ano' if mes_legado else 'mes_atual')
        ).strip()
        mes_referencia = (
            request.args.get('mes_referencia')
            or mes_legado
            or hoje.strftime('%Y-%m')
        ).strip()
        data_inicio_informada = (request.args.get('data_inicio') or '').strip()
        data_fim_informada = (request.args.get('data_fim') or '').strip()

        pratica = (
            request.args.get('pratica')
            or ''
        ).strip()
        checklist_filtro_id = None
        if pratica.startswith('checklist_configuravel:'):
            _, checklist_filtro_valor = pratica.split(':', 1)
            try:
                checklist_filtro_id = int(checklist_filtro_valor)
            except (TypeError, ValueError):
                pratica = ''

        lider_id = request.args.get(
            'lider_id',
            type=int
        )

        # =========================================================
        # ORDENAÇÃO
        # =========================================================

        ordenar_por = (
            request.args.get('ordenar_por')
            or 'data_programada'
        ).strip()

        direcao = (
            request.args.get('direcao')
            or 'desc'
        ).strip().lower()

        if direcao not in [
            'asc',
            'desc'
        ]:
            direcao = 'desc'

        colunas_ordenacao = {
            'agendamento_id': 'vw.agendamento_id',
            'data_programada': 'vw.data_programada',
            'data_realizada': 'vw.data_realizada',
            'pratica': 'vw.pratica',
            'lider': 'lider.nome',
            'resultado_programacao': (
                'vw.resultado_programacao'
            ),
            'classificacao_aderencia': (
                'vw.classificacao_aderencia'
            ),
        }

        coluna_ordenacao = colunas_ordenacao.get(
            ordenar_por,
            'vw.data_programada'
        )

        # =========================================================
        # PAGINAÇÃO
        # =========================================================

        pagina = request.args.get(
            'pagina',
            default=1,
            type=int
        )

        pagina = max(
            pagina,
            1
        )

        # Quantidade fixa para manter o padrão do sistema.
        por_pagina = 25

        # =========================================================
        # TRATAMENTO DO PERÍODO
        # =========================================================

        try:
            inicio_periodo, fim_periodo, mes_selecionado = (
                _resolver_periodo_aderencia(
                    periodo_selecionado,
                    mes_referencia,
                    data_inicio_informada,
                    data_fim_informada,
                    hoje.date()
                )
            )
            data_inicio = inicio_periodo.strftime('%Y-%m-%d')
            data_fim = fim_periodo.strftime('%Y-%m-%d')

        except ValueError as erro_periodo:
            flash(str(erro_periodo), 'warning')

            return redirect(
                url_for(
                    'main.relatorio_aderencia_ssma'
                )
            )

        try:
            conn = get_db_connection()

            cursor = conn.cursor(
                dictionary=True
            )

            # =====================================================
            # FILTROS SQL
            # =====================================================

            condicoes = [
                'vw.data_programada BETWEEN %s AND %s',
                'lider.centro_custos_id = %s'
            ]

            parametros = [
                data_inicio,
                data_fim,
                centro_custo_usuario_id
            ]

            if checklist_filtro_id:
                condicoes.extend([
                    "vw.pratica = 'checklist_configuravel'",
                    'ag_rel.checklist_modelo_id = %s'
                ])
                parametros.append(checklist_filtro_id)
            elif pratica:
                condicoes.append(
                    'vw.pratica = %s'
                )

                parametros.append(
                    pratica
                )

            if lider_id:
                condicoes.append(
                    'vw.lider_id = %s'
                )

                parametros.append(
                    lider_id
                )

            where_sql = ' AND '.join(
                condicoes
            )

            joins_checklist_sql = """
                LEFT JOIN agendamentos_ssma ag_rel
                    ON ag_rel.id = vw.agendamento_id
                LEFT JOIN checklist_modelos checklist_modelo
                    ON checklist_modelo.id = ag_rel.checklist_modelo_id
                LEFT JOIN checklist_execucoes checklist_execucao
                    ON checklist_execucao.id = vw.registro_executado_id
                   AND vw.pratica = 'checklist_configuravel'
            """

            resultado_programacao_sql = """
                CASE
                    WHEN vw.pratica <> 'checklist_configuravel'
                        THEN vw.resultado_programacao
                    WHEN vw.status_agendamento = 'cancelada'
                        THEN 'Cancelada'
                    WHEN vw.registro_executado_id IS NULL
                         AND vw.data_programada >= CURDATE()
                        THEN 'Pendente'
                    WHEN vw.registro_executado_id IS NULL
                        THEN 'Não cumprida'
                    WHEN DATE(checklist_execucao.concluido_em) = vw.data_programada
                        THEN 'Cumprida na data programada'
                    WHEN DATE(checklist_execucao.concluido_em) < vw.data_programada
                        THEN 'Cumprida antecipadamente'
                    WHEN DATE(checklist_execucao.concluido_em) > vw.data_programada
                        THEN 'Cumprida com atraso'
                    ELSE 'Situação não identificada'
                END
            """

            # =====================================================
            # 1. INDICADORES GERAIS
            # =====================================================

            cursor.execute(f"""
                SELECT
                    COUNT(*) AS total_programado,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.registro_executado_id
                                     IS NOT NULL
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_concluido,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN ({resultado_programacao_sql}) IN (
                                    'Cumprida na data programada',
                                    'Cumprida antecipadamente'
                                )
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_no_prazo,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN ({resultado_programacao_sql}) =
                                     'Cumprida com atraso'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_com_atraso,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Aderente'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_aderente,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Aderente com ressalva'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_com_ressalva,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Não aderente'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_nao_aderente,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Pendente'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_pendente,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Cancelada'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_cancelado,

                    COALESCE(
                        ROUND(
                            100.0
                            * SUM(
                                CASE
                                    WHEN vw.classificacao_aderencia =
                                         'Aderente'
                                        THEN 1
                                    ELSE 0
                                END
                            )
                            / NULLIF(
                                SUM(
                                    CASE
                                        WHEN vw.classificacao_aderencia
                                             IN (
                                                'Aderente',
                                                'Aderente com ressalva',
                                                'Não aderente'
                                             )
                                            THEN 1
                                        ELSE 0
                                    END
                                ),
                                0
                            ),
                            2
                        ),
                        0
                    ) AS percentual_aderencia,

                    COALESCE(
                        ROUND(
                            100.0
                            * SUM(
                                CASE
                                    WHEN vw.registro_executado_id
                                         IS NOT NULL
                                        THEN 1
                                    ELSE 0
                                END
                            )
                            / NULLIF(
                                SUM(
                                    CASE
                                        WHEN vw.classificacao_aderencia
                                             <> 'Cancelada'
                                            THEN 1
                                        ELSE 0
                                    END
                                ),
                                0
                            ),
                            2
                        ),
                        0
                    ) AS percentual_execucao

                FROM vw_aderencia_agendamentos_ssma vw

                INNER JOIN usuarios lider
                    ON lider.id = vw.lider_id

                {joins_checklist_sql}

                WHERE {where_sql}
            """, tuple(parametros))

            dados_indicadores = (
                cursor.fetchone()
                or {}
            )

            indicadores = {
                'total_programado': int(
                    dados_indicadores.get(
                        'total_programado'
                    )
                    or 0
                ),

                'total_concluido': int(
                    dados_indicadores.get(
                        'total_concluido'
                    )
                    or 0
                ),

                'total_no_prazo': int(
                    dados_indicadores.get(
                        'total_no_prazo'
                    )
                    or 0
                ),

                'total_com_atraso': int(
                    dados_indicadores.get(
                        'total_com_atraso'
                    )
                    or 0
                ),

                'total_aderente': int(
                    dados_indicadores.get(
                        'total_aderente'
                    )
                    or 0
                ),

                'total_com_ressalva': int(
                    dados_indicadores.get(
                        'total_com_ressalva'
                    )
                    or 0
                ),

                'total_nao_aderente': int(
                    dados_indicadores.get(
                        'total_nao_aderente'
                    )
                    or 0
                ),

                'total_pendente': int(
                    dados_indicadores.get(
                        'total_pendente'
                    )
                    or 0
                ),

                'total_cancelado': int(
                    dados_indicadores.get(
                        'total_cancelado'
                    )
                    or 0
                ),

                'percentual_aderencia': float(
                    dados_indicadores.get(
                        'percentual_aderencia'
                    )
                    or 0
                ),

                'percentual_execucao': float(
                    dados_indicadores.get(
                        'percentual_execucao'
                    )
                    or 0
                )
            }

            # =====================================================
            # 2. RESUMO POR PRÁTICA
            # =====================================================

            cursor.execute(f"""
                SELECT
                    vw.pratica,

                    CASE
                        WHEN vw.pratica = 'hora_seguranca'
                            THEN 'Hora de Segurança'

                        WHEN vw.pratica = 'auditoria_padrao'
                            THEN 'Auditoria de Padrão'

                        WHEN vw.pratica = 'ifs'
                            THEN 'IFS'
                        WHEN vw.pratica = 'observacao_comportamental'
                            THEN 'Observação Comportamental'

                        WHEN vw.pratica = 'checklist_configuravel'
                            THEN COALESCE(checklist_modelo.nome, 'Checklist configurável')

                        ELSE vw.pratica
                    END AS pratica_nome,

                    COUNT(*) AS total_programado,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.registro_executado_id
                                     IS NOT NULL
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_concluido,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Aderente'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_aderente,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Aderente com ressalva'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_com_ressalva,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Não aderente'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_nao_aderente,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Pendente'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_pendente,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN vw.classificacao_aderencia =
                                     'Cancelada'
                                    THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_cancelado,

                    COALESCE(
                        ROUND(
                            100.0
                            * SUM(
                                CASE
                                    WHEN vw.classificacao_aderencia =
                                         'Aderente'
                                        THEN 1
                                    ELSE 0
                                END
                            )
                            / NULLIF(
                                SUM(
                                    CASE
                                        WHEN vw.classificacao_aderencia
                                             IN (
                                                'Aderente',
                                                'Aderente com ressalva',
                                                'Não aderente'
                                             )
                                            THEN 1
                                        ELSE 0
                                    END
                                ),
                                0
                            ),
                            2
                        ),
                        0
                    ) AS percentual_aderencia

                FROM vw_aderencia_agendamentos_ssma vw

                INNER JOIN usuarios lider
                    ON lider.id = vw.lider_id

                {joins_checklist_sql}

                WHERE {where_sql}

                GROUP BY
                    vw.pratica,
                    checklist_modelo.id,
                    checklist_modelo.nome

                ORDER BY
                    pratica_nome
            """, tuple(parametros))

            resumo_praticas = (
                cursor.fetchall()
                or []
            )

            for resumo in resumo_praticas:
                resumo['total_programado'] = int(
                    resumo.get('total_programado')
                    or 0
                )

                resumo['total_concluido'] = int(
                    resumo.get('total_concluido')
                    or 0
                )

                resumo['total_aderente'] = int(
                    resumo.get('total_aderente')
                    or 0
                )

                resumo['total_com_ressalva'] = int(
                    resumo.get('total_com_ressalva')
                    or 0
                )

                resumo['total_nao_aderente'] = int(
                    resumo.get('total_nao_aderente')
                    or 0
                )

                resumo['total_pendente'] = int(
                    resumo.get('total_pendente')
                    or 0
                )

                resumo['total_cancelado'] = int(
                    resumo.get('total_cancelado')
                    or 0
                )

                resumo['percentual_aderencia'] = float(
                    resumo.get('percentual_aderencia')
                    or 0
                )

            # Consolidação mensal, sem criar vínculo artificial entre uma
            # solicitação do Fluig e um agendamento individual do TrackPlan.
            deve_consolidar_observacao = (
                pratica in {'', 'observacao_comportamental'}
                and feature_enabled(FEATURE_OBSERVACAO_COMPORTAMENTAL)
            )
            if deve_consolidar_observacao:
                if not any(
                    item.get('pratica') == 'observacao_comportamental'
                    for item in resumo_praticas
                ):
                    resumo_praticas.append({
                        'pratica': 'observacao_comportamental',
                        'pratica_nome': 'Observação Comportamental',
                        'total_programado': 0,
                        'total_concluido': 0,
                        'total_aderente': 0,
                        'total_com_ressalva': 0,
                        'total_nao_aderente': 0,
                        'total_pendente': 0,
                        'total_cancelado': 0,
                        'percentual_aderencia': 0.0,
                    })
                condicoes_fluig = [
                    'r.data_observacao BETWEEN %s AND %s',
                    "r.status = 'concluida'",
                    'observador_fluig.centro_custos_id = %s',
                ]
                parametros_fluig = [
                    data_inicio, data_fim, centro_custo_usuario_id
                ]
                if lider_id:
                    condicoes_fluig.append('observador_fluig.id = %s')
                    parametros_fluig.append(lider_id)

                cursor.execute(f"""
                    SELECT COUNT(*) AS total_executado
                    FROM oc_fluig_registros r
                    INNER JOIN usuarios observador_fluig
                        ON observador_fluig.ativo = 1
                       AND (
                            CAST(TRIM(observador_fluig.matricula) AS BINARY) =
                                CAST(TRIM(r.observador_matricula) AS BINARY)
                            OR CAST(TRIM(observador_fluig.nome) AS BINARY) =
                                CAST(TRIM(r.observador_nome) AS BINARY)
                       )
                    WHERE {' AND '.join(condicoes_fluig)}
                """, tuple(parametros_fluig))
                total_fluig = int(
                    (cursor.fetchone() or {}).get('total_executado') or 0
                )
                _consolidar_observacao_fluig(
                    indicadores, resumo_praticas, total_fluig
                )

            # =====================================================
            # 3. TOTAL DE REGISTROS
            # =====================================================

            cursor.execute(f"""
                SELECT
                    COUNT(*) AS total_registros

                FROM vw_aderencia_agendamentos_ssma vw

                INNER JOIN usuarios lider
                    ON lider.id = vw.lider_id

                {joins_checklist_sql}

                WHERE {where_sql}
            """, tuple(parametros))

            resultado_total = (
                cursor.fetchone()
                or {}
            )

            total_registros = int(
                resultado_total.get(
                    'total_registros'
                )
                or 0
            )

            total_paginas = max(
                (
                    total_registros
                    + por_pagina
                    - 1
                ) // por_pagina,
                1
            )

            if pagina > total_paginas:
                pagina = total_paginas

            offset = (
                pagina - 1
            ) * por_pagina

            # =====================================================
            # 4. TABELA ANALÍTICA
            # =====================================================

            parametros_tabela = (
                parametros
                + [
                    por_pagina,
                    offset
                ]
            )

            cursor.execute(f"""
                SELECT
                    vw.*,

                    ({resultado_programacao_sql})
                        AS resultado_programacao_efetivo,

                    checklist_modelo.nome AS checklist_nome,
                    DATE(checklist_execucao.concluido_em)
                        AS checklist_data_realizada,
                    checklist_execucao.executor_id
                        AS checklist_executor_id,
                    executor_checklist.nome
                        AS checklist_executor_nome,
                    executor_checklist.matricula
                        AS checklist_executor_matricula,

                    lider.nome AS lider_nome,
                    lider.matricula AS lider_matricula,

                    executor.nome AS executor_nome,
                    executor.matricula AS executor_matricula,

                    tema_programado.nome
                        AS tema_programado_nome,

                    tema_realizado.nome
                        AS tema_realizado_nome,

                    colaborador_previsto.nome
                        AS colaborador_previsto_nome,

                    auditado_realizado.nome
                        AS auditado_realizado_nome,

                    procedimento_programado.titulo
                        AS procedimento_programado_nome,

                    procedimento_realizado.titulo
                        AS procedimento_realizado_nome

                FROM vw_aderencia_agendamentos_ssma vw

                INNER JOIN usuarios lider
                    ON lider.id = vw.lider_id

                {joins_checklist_sql}

                LEFT JOIN usuarios executor
                    ON executor.id = vw.executor_id

                LEFT JOIN usuarios executor_checklist
                    ON executor_checklist.id = checklist_execucao.executor_id

                LEFT JOIN hs_temas tema_programado
                    ON tema_programado.id =
                       vw.tema_programado_id

                LEFT JOIN hs_temas tema_realizado
                    ON tema_realizado.id =
                       vw.tema_realizado_id

                LEFT JOIN usuarios colaborador_previsto
                    ON colaborador_previsto.id =
                       vw.colaborador_previsto_id

                LEFT JOIN usuarios auditado_realizado
                    ON auditado_realizado.id =
                       vw.auditado_realizado_id

                LEFT JOIN procedimentos procedimento_programado
                    ON procedimento_programado.id =
                       vw.procedimento_programado_id

                LEFT JOIN procedimentos procedimento_realizado
                    ON procedimento_realizado.id =
                       vw.procedimento_realizado_id

                WHERE {where_sql}

                ORDER BY
                    {coluna_ordenacao} {direcao.upper()},
                    vw.agendamento_id DESC

                LIMIT %s
                OFFSET %s
            """, tuple(parametros_tabela))

            registros = (
                cursor.fetchall()
                or []
            )

            for registro in registros:
                registro['resultado_programacao'] = (
                    registro.get('resultado_programacao_efetivo')
                    or registro.get('resultado_programacao')
                )
                if registro.get('pratica') == 'checklist_configuravel':
                    registro['pratica_nome'] = (
                        registro.get('checklist_nome')
                        or 'Checklist configurável'
                    )
                    registro['data_realizada'] = registro.get(
                        'checklist_data_realizada'
                    )
                    registro['executor_id'] = registro.get(
                        'checklist_executor_id'
                    )
                    registro['executor_nome'] = registro.get(
                        'checklist_executor_nome'
                    )
                    registro['executor_matricula'] = registro.get(
                        'checklist_executor_matricula'
                    )
                    if (registro.get('data_realizada')
                            and registro.get('data_programada')):
                        registro['dias_desvio_data'] = (
                            registro['data_realizada']
                            - registro['data_programada']
                        ).days

            _carregar_desvios_execucao(
                cursor,
                registros
            )

            # =====================================================
            # 5. LÍDERES DO CENTRO DE CUSTO
            # =====================================================

            cursor.execute("""
                SELECT
                    id,
                    nome,
                    matricula
                FROM usuarios
                WHERE ativo = 1
                  AND centro_custos_id = %s
                  AND pode_ser_lider_ssma = 1
                ORDER BY nome
            """, (centro_custo_usuario_id,))

            lideres = (
                cursor.fetchall()
                or []
            )

            cursor.execute("""
                SELECT DISTINCT
                    checklist_modelo.id,
                    checklist_modelo.nome
                FROM agendamentos_ssma agendamento
                INNER JOIN usuarios lider_agendamento
                    ON lider_agendamento.id = agendamento.lider_id
                INNER JOIN checklist_modelos checklist_modelo
                    ON checklist_modelo.id = agendamento.checklist_modelo_id
                WHERE agendamento.pratica = 'checklist_configuravel'
                  AND lider_agendamento.centro_custos_id = %s
                ORDER BY checklist_modelo.nome
            """, (centro_custo_usuario_id,))
            checklists_relatorio = cursor.fetchall() or []

            # Garante que o ID recebido pertence ao CC e é líder SSMA.
            lider_selecionado = None

            if lider_id:
                lider_selecionado = next(
                    (
                        lider
                        for lider in lideres
                        if lider['id'] == lider_id
                    ),
                    None
                )

                if not lider_selecionado:
                    flash(
                        'O líder selecionado não pertence ao seu centro de custo.',
                        'warning'
                    )

                    return redirect(
                        url_for(
                            'main.relatorio_aderencia_ssma',
                            periodo=periodo_selecionado,
                            mes_referencia=mes_referencia,
                            data_inicio=data_inicio_informada,
                            data_fim=data_fim_informada,
                            pratica=pratica
                        )
                    )

            # =====================================================
            # 6. PAGINAÇÃO
            # =====================================================

            paginacao = {
                'pagina_atual': pagina,
                'por_pagina': por_pagina,
                'total_registros': total_registros,
                'total_paginas': total_paginas,
                'tem_anterior': pagina > 1,
                'tem_proxima': pagina < total_paginas,
                'pagina_anterior': (
                    pagina - 1
                    if pagina > 1
                    else None
                ),
                'pagina_proxima': (
                    pagina + 1
                    if pagina < total_paginas
                    else None
                )
            }

            return render_template(
                'relatorio_aderencia_ssma.html',

                registros=registros,
                indicadores=indicadores,
                resumo_praticas=resumo_praticas,

                lideres=lideres,
                lider_selecionado=lider_selecionado,

                paginacao=paginacao,

                mes_selecionado=mes_selecionado,
                periodo_selecionado=periodo_selecionado,
                opcoes_periodo=opcoes_periodo,
                mes_referencia=mes_referencia,
                data_inicio_selecionada=data_inicio,
                data_fim_selecionada=data_fim,
                pratica_selecionada=pratica,
                lider_id_selecionado=lider_id,
                checklists_relatorio=checklists_relatorio,

                ordenar_por=ordenar_por,
                direcao=direcao
            )

        except Exception as e:

            if conn:
                conn.rollback()

            flash(
                f'Erro ao gerar o relatório de aderência: {e}',
                'danger'
            )

            return redirect(
                url_for('main.dashboard')
            )

        finally:

            if cursor:
                try:
                    cursor.close()
                except Exception:
                    pass

            if conn:
                try:
                    conn.close()
                except Exception:
                    pass


