CREATE OR REPLACE VIEW DTI_VW_ACESSOS_REFEITORIO AS
SELECT
    x.codcoligada,
    x.codifili,
    x.estado AS estadofilial,
    x.razasoci,
    x.centrocusto,
    x.nomecentcust,
    x.chapa,
    x.nomepess,
    x.dataaces,
    x.equipamento,
    x.refeicao,
    x.hora_acesso
FROM
(
    SELECT
        d.*,

        ROW_NUMBER() OVER
        (
            PARTITION BY
                d.codcoligada,
                d.chapa,

                CASE
                    WHEN d.refeicao = 'fora_horario'
                    THEN TO_DATE('01/01/1900', 'DD/MM/YYYY')
                    ELSE d.dt_refeicao
                END,

                d.refeicao,

                CASE
                    WHEN d.refeicao = 'fora_horario'
                    THEN ROWIDTOCHAR(d.rid)
                    ELSE NULL
                END

            ORDER BY
                d.dataaces,
                d.horaaces
        ) AS rn_refeicao

    FROM
    (
        SELECT
            c.*,

            /*
              Ajuste para o jantar de Sergipe que atravessa
              a meia-noite.

              Exemplo:
              28/08 22:30 -> jantar do dia 28
              29/08 00:15 -> jantar do dia 28
            */
            CASE
                WHEN c.estado = 'SE'
                 AND c.refeicao = 'Jantar'
                 AND c.horaaces BETWEEN 1 AND 35
                THEN TRUNC(c.dataaces) - 1

                ELSE TRUNC(c.dataaces)
            END AS dt_refeicao

        FROM
        (
            SELECT
                b.*,

                CASE

                    /* =========================
                       ALAGOAS
                       ========================= */

                    /* 04:45 até 06:30 */
                    WHEN b.estado = 'AL'
                     AND b.horaaces BETWEEN 285 AND 390
                    THEN 'Cafe'

                    /* 11:00 até 14:15 */
                    WHEN b.estado = 'AL'
                     AND b.horaaces BETWEEN 660 AND 855
                    THEN 'Almoço'

                    /* 18:30 até 23:59 */
                    WHEN b.estado = 'AL'
                     AND b.horaaces BETWEEN 1110 AND 1439
                    THEN 'Jantar'


                    /* =========================
                       SERGIPE
                       ========================= */

                    /* 04:50 até 06:15 */
                    WHEN b.estado = 'SE'
                     AND b.horaaces BETWEEN 290 AND 375
                    THEN 'Cafe'

                    /* 09:25 até 09:50 */
                    WHEN b.estado = 'SE'
                     AND b.horaaces BETWEEN 565 AND 590
                    THEN 'Lanche'

                    /* 11:25 até 13:30 */
                    WHEN b.estado = 'SE'
                     AND b.horaaces BETWEEN 685 AND 810
                    THEN 'Almoço'

                    /* 15:55 até 16:20 */
                    WHEN b.estado = 'SE'
                     AND b.horaaces BETWEEN 955 AND 980
                    THEN 'Lanche Tarde'

                    /* 21:55 até 23:59 */
                    WHEN b.estado = 'SE'
                     AND b.horaaces BETWEEN 1315 AND 1439
                    THEN 'Jantar'

                    /* 00:01 até 00:35 */
                    WHEN b.estado = 'SE'
                     AND b.horaaces BETWEEN 1 AND 35
                    THEN 'Jantar'

                    /* 02:55 até 03:25 */
                    WHEN b.estado = 'SE'
                     AND b.horaaces BETWEEN 175 AND 205
                    THEN 'Lanche Noite'

                    ELSE 'fora_horario'

                END AS refeicao

            FROM
            (
                SELECT
                    rmfunc.codcoligada,
                    rmfunc.codfilial AS codifili,
                    rmfunc.estado,
                    rmfunc.empresa AS razasoci,
                    rmfunc.centrocusto,
                    rmfunc.nomecentcust,
                    rmfunc.chapa,
                    c.nomepess,
                    a.dataaces,
                    d.desccole AS equipamento,
                    a.horaaces,
                    a.ROWID AS rid,

                    LPAD(
                        TRUNC(a.horaaces / 60),
                        2,
                        '0'
                    )
                    || ':'
                    || LPAD(
                        MOD(a.horaaces, 60),
                        2,
                        '0'
                    ) AS hora_acesso

                FROM tbpessoa c

                INNER JOIN tbcolab b
                    ON b.idpessoa = c.idpessoa

                INNER JOIN
                (
                    SELECT
                        hc.idcolab,
                        hc.icard,

                        ROW_NUMBER() OVER
                        (
                            PARTITION BY hc.idcolab
                            ORDER BY hc.datainic DESC
                        ) AS rn

                    FROM tbhistocrach hc
                ) hc_final
                    ON hc_final.idcolab = b.idcolab
                   AND hc_final.rn = 1

                INNER JOIN tbmarcaacess a
                    ON a.icard = hc_final.icard

                INNER JOIN tbcodin d
                    ON d.codiplan = a.codiplan
                   AND d.codicole = a.codicole

                INNER JOIN tbtipoacess
                    ON tbtipoacess.tipoaces = a.tipoaces

                INNER JOIN
                (
                    SELECT
                        pfunc.codcoligada,
                        pfunc.codfilial,
                        gfilial.nome AS empresa,
                        gfilial.estado,
                        pfunc.chapa,

                        pfunc.codcoligada
                        || LPAD(
                            pfunc.chapa,
                            8,
                            '0'
                        ) AS icard,

                        psecao.nrocencustocont AS centrocusto,
                        gccusto.nome AS nomecentcust

                    FROM pfunc@rm_link

                    INNER JOIN psecao@rm_link
                        ON psecao.codcoligada = pfunc.codcoligada
                       AND psecao.codfilial = pfunc.codfilial
                       AND psecao.codigo = pfunc.codsecao

                    INNER JOIN gfilial@rm_link
                        ON gfilial.codcoligada = pfunc.codcoligada
                       AND gfilial.codfilial = pfunc.codfilial

                    INNER JOIN gccusto@rm_link
                        ON gccusto.codcoligada = psecao.codcoligada
                       AND gccusto.codccusto =
                           psecao.nrocencustocont

                ) rmfunc
                    ON rmfunc.icard = a.icard

                WHERE a.tipoaces IN ('1', '2', '8', '9')

            ) b

        ) c

    ) d

) x

WHERE x.rn_refeicao = 1

ORDER BY
    x.dataaces,
    x.chapa,
    x.horaaces;
