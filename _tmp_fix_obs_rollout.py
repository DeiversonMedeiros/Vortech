# -*- coding: utf-8 -*-
"""Teste rápido DE→PARA da observação rollout. Não commit."""
from __future__ import annotations

from importar_planilha import normalizar_observacao_rollout

PARA = """13/11/26 - URBANÍSTICO: Finalizado - AMBIENTAL: Finalizado
06/11/26 - URBANÍSTICO: Finalizado - AMBIENTAL: Finalizado.
30/10/26 - URBANÍSTICO - AMBIENTAL - Finalizados.
23/10/26 - RFI em 30/09/26  - URBANÍSTICO - AMBIENTAL - Finalizados.
16/10/26 - RFI em 30/09/26 - URBANÍSTICO - AMBIENTAL - Finalizados.
09/10/26 - RFI em 30/09/26 - URBANÍSTICO - AMBIENTAL - Finalizados.
02/10/26 - RFI em 30/09/26 - URBANÍSTICO - AMBIENTAL - Finalizados.
25/09/26 - URBANÍSTICO - AMBIENTAL - Finalizados - Site em Obras - Previsão de RFI - 30/09/26.
18/09/26 - URBANÍSTICO - Alvará emitido - 15/09/26 - AMBIENTAL - Finalizado. Inicio de obras -17/09/26.
11/09/26 - URBANÍSTICO - em andamento - AMBIENTAL - Finalizado. Inicio de obras - Previsto para 16/09/26.
04/09/26 - URBANÍSTICO - em andamento - AMBIENTAL - Finalizado.
28/08/26 - Dispensa Ambiental Estadual em 12/08/26 - Licenciamento Urbanístico - Aguarda CUOS.
21/08/26 - Dispensa Ambiental Estadual em 12/08/26 - Licenciamento Urbanístico - Aguarda CUOS 
14/08/26 - Dispensa Ambiental Estadual em 12/08/26 - Licenciamento Urbanístico - Aguarda CUOS - Previsão - 20/08
07/08/26 - Contrato assinado - Protocolo da Dispensa Ambiental Estadual em 04/08/26.
31/07/26 - Candidato "A" qualificado - Em assinatura de contrato - Prev: W32.
24/07/26 -Candidato "A" qualificado - Valor de R$ 650,00 aprovado pela TIM. Aguardando documentação completa.
17/07/26 - Candidato "A" qualificado - Valor de R$ 650,00 aprovado pela TIM. Aguardando documentação do proprietário.
10/07/26 - Candidato "A" qualificado - Em tratativas para busca de documentação - Previsão - W29.
03/07/26 - Qualificado candidato "A" - Ainda aguardando a documentação do proprietário.
26/06/26 - Aguardando  documentação completa para chancela e a assinatura de contrato.
19/06/26 - Qualificado candidato "A" -  Coleta de documentação para chancela e a assinatura de contrato.
12/06/26 - Aguardando documentação para chancela e assinatura de contrato.
05/06/26 - Aguardando assinatura de contrato.
29/05/26 - Encaminhado para TIM solicitação de aprovação de valores adicional ao combo"""


def main() -> None:
    de_quebrado = (
        "23/10/26 - RFI em\n"
        "30/09/26  - URBANÍSTICO - AMBIENTAL - Finalizados.\n"
        "25/09/26 - URBANÍSTICO - AMBIENTAL - Finalizados - Site em Obras - "
        "Previsão de RFI - 30/09/26.\n"
        "18/09/26 - URBANÍSTICO - Alvará emitido - 15/09/26 - AMBIENTAL - "
        "Finalizado. Inicio de obras -17/09/26.\n"
        "28/08/26 - Dispensa Ambiental Estadual em 12/08/26 - "
        "Licenciamento Urbanístico - Aguarda CUOS."
    )
    got = normalizar_observacao_rollout(de_quebrado)
    assert "RFI em 30/09/26" in got
    assert "RFI em\n30/09/26" not in got
    assert "Previsão de RFI - 30/09/26" in got
    assert "emitido - 15/09/26" in got
    assert "Estadual em 12/08/26" in got
    print("OK: heal após 'em' / mid-line")

    flat = (
        "13/11/26 - URBANÍSTICO: Finalizado - AMBIENTAL: Finalizado."
        "06/11/26 - URBANÍSTICO: Finalizado - AMBIENTAL: Finalizado."
        "30/10/26 - URBANÍSTICO - AMBIENTAL - Finalizados."
        "23/10/26 - RFI em 30/09/26 - URBANÍSTICO - AMBIENTAL - Finalizados."
        "16/10/26 - RFI em 30/09/26 - URBANÍSTICO - AMBIENTAL - Finalizados."
    )
    norm = normalizar_observacao_rollout(flat)
    linhas = [l for l in norm.split("\n") if l.strip()]
    assert len(linhas) == 5, (len(linhas), linhas)
    assert "RFI em 30/09/26" in linhas[3]
    assert normalizar_observacao_rollout(norm) == norm
    print("OK: flat → entradas; idempotente")

    assert normalizar_observacao_rollout(PARA) == PARA
    print("OK: PARA idempotente; linhas =", len(PARA.splitlines()))
    print("--- amostra ---")
    print("\n".join(PARA.splitlines()[:5]))


if __name__ == "__main__":
    main()
