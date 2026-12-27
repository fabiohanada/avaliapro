from datetime import date


def calcular_idade(data_nascimento):
    hoje = date.today()
    return hoje.year - data_nascimento.year - (
        (hoje.month, hoje.day) < (data_nascimento.month, data_nascimento.day)
    )


def _normalizar_sexo(sexo):
    s = (sexo or 'M').strip().upper()
    return s if s in ('M', 'F', 'O') else 'M'


def calcular_composicao_corporal(avaliacao):
    """
    Calcula IMC, RCQ, Densidade Corporal (Jackson & Pollock 7 Dobras),
    % de Gordura (Siri), Massa Magra e Massa Gorda.
    Suporta sexo 'M' (Masculino), 'F' (Feminino) e 'O' (Outros).
    """
    peso = float(avaliacao.peso)
    altura = float(avaliacao.altura)

    # 1. IMC
    imc = round(peso / (altura ** 2), 2) if altura > 0 else 0

    # 2. Relação Cintura-Quadril (RCQ)
    rcq = 0
    if avaliacao.cintura and avaliacao.quadril and float(avaliacao.quadril) > 0:
        rcq = round(float(avaliacao.cintura) / float(avaliacao.quadril), 2)

    # 3. Jackson & Pollock 7 Dobras (mm)
    dobras = [
        avaliacao.peitoral, avaliacao.axilar_media, avaliacao.subescapular,
        avaliacao.tricipital, avaliacao.bicipital, avaliacao.suprailiaca,
        avaliacao.abdominal, avaliacao.coxa, avaliacao.panturrilha_dobra,
    ]
    soma_dobras = sum(float(d) for d in dobras if d is not None)
    idade = calcular_idade(avaliacao.aluno.data_nascimento)
    sexo = _normalizar_sexo(avaliacao.aluno.sexo)

    if soma_dobras > 0:
        densidade_m = (
            1.112
            - (0.00043499 * soma_dobras)
            + (0.00000055 * (soma_dobras ** 2))
            - (0.00028826 * idade)
        )
        densidade_f = (
            1.097
            - (0.00046971 * soma_dobras)
            + (0.00000056 * (soma_dobras ** 2))
            - (0.00012828 * idade)
        )

        if sexo == 'M':
            densidade = densidade_m
        elif sexo == 'F':
            densidade = densidade_f
        else:
            densidade = (densidade_m + densidade_f) / 2.0

        percentual_gordura = round(((4.95 / densidade) - 4.50) * 100, 2)
    else:
        # Fallback caso o professor preencha apenas medidas básicas sem dobras
        ajuste_m = -10.8
        ajuste_f = 0.0
        if sexo == 'M':
            ajuste_sexo = ajuste_m
        elif sexo == 'F':
            ajuste_sexo = ajuste_f
        else:
            ajuste_sexo = (ajuste_m + ajuste_f) / 2.0

        percentual_gordura = round((1.20 * imc) + (0.23 * idade) + ajuste_sexo - 5.4, 2)

    percentual_gordura = max(3.0, min(percentual_gordura, 60.0))
    massa_gorda = round(peso * (percentual_gordura / 100), 2)
    massa_magra = round(peso - massa_gorda, 2)

    return {
        'imc': imc,
        'rcq': rcq,
        'soma_dobras': round(soma_dobras, 1),
        'percentual_gordura': percentual_gordura,
        'massa_magra': massa_magra,
        'massa_gorda': massa_gorda,
    }


def gerar_insights_automaticos(aluno, ultima_avaliacao):
    """Gera cards interativos personalizados para o Portal do Aluno."""
    if not ultima_avaliacao:
        return []

    peso = float(ultima_avaliacao.peso)
    agua_litros = round((peso * 35) / 1000, 1)

    insights = [
        {
            'icone': '💧',
            'titulo': f'Meta de Hidratação: {agua_litros}L / dia',
            'descricao': f'Baseado no seu peso atual de {peso} kg (35ml/kg), manter essa ingestão acelera a recuperação muscular e o metabolismo.',
            'cor': 'cyan',
        }
    ]

    if aluno.objetivo == 'HIPERTROFIA':
        insights.append({
            'icone': '🏋️',
            'titulo': 'Ideia de Treino: Sobrecarga Progressiva + Drop-Set',
            'descricao': 'Para otimizar seu ganho de massa magra, aplique Drop-Set apenas na última série dos exercícios isoladores e registre suas cargas.',
            'cor': 'emerald',
        })
    elif aluno.objetivo == 'EMAGRECIMENTO':
        insights.append({
            'icone': '🔥',
            'titulo': 'Ideia de Treino: Finalizador Metabólico (HIIT 12 min)',
            'descricao': 'Após o treino de força, faça 8 tiros de 30s em alta intensidade por 60s de descanso ativo para potencializar a oxidação de gordura.',
            'cor': 'amber',
        })
    else:
        insights.append({
            'icone': '⚡',
            'titulo': 'Ideia de Treino: Circuito Funcional & Mobilidade',
            'descricao': 'Combine exercícios multiarticulares com intervalos curtos (45s) para elevar o condicionamento cardiorrespiratório.',
            'cor': 'indigo',
        })

    return insights


CORES_PADRAO_RESULTADOS = {
    'gordura_atual': '#ffffff',
    'gordura_ideal': '#ffffff',
    'peso_atual': '#ffffff',
    'massa_gorda': '#ffffff',
    'massa_magra': '#ffffff',
    'peso_ideal': '#ffffff',
    'peso_excesso': '#ffffff',
    'imc': '#ffffff',
    'rcq': '#ffffff',
}


def _normalizar_hex(valor, fallback):
    if not valor:
        return fallback
    cor = str(valor).strip().lower()
    if not cor.startswith('#'):
        cor = f'#{cor}'
    if len(cor) == 4:
        cor = '#' + ''.join(c * 2 for c in cor[1:])
    if len(cor) == 7 and all(c in '0123456789abcdef' for c in cor[1:]):
        return cor
    return fallback


def calcular_metricas_ideais(avaliacao):
    peso = float(avaliacao.peso)
    pct_gordura = (
        float(avaliacao.gordura_atual_manual)
        if avaliacao.gordura_atual_manual is not None
        else float(avaliacao.percentual_gordura)
    )
    massa_gorda = (
        float(avaliacao.massa_gorda_manual)
        if avaliacao.massa_gorda_manual is not None
        else round(peso * (pct_gordura / 100.0), 2)
    )
    massa_magra = (
        float(avaliacao.massa_magra_manual)
        if avaliacao.massa_magra_manual is not None
        else round(peso - massa_gorda, 2)
    )

    sexo = _normalizar_sexo(avaliacao.aluno.sexo)
    if sexo == 'F':
        gordura_ideal_default = 18.0
    elif sexo == 'M':
        gordura_ideal_default = 15.0
    else:
        gordura_ideal_default = 16.5

    gordura_ideal_pct = (
        float(avaliacao.gordura_ideal_manual)
        if avaliacao.gordura_ideal_manual is not None
        else gordura_ideal_default
    )

    divisor = max(0.1, 1.0 - (gordura_ideal_pct / 100.0))
    peso_ideal_calc = round(massa_magra / divisor, 2)
    peso_ideal = (
        float(avaliacao.peso_ideal_manual)
        if avaliacao.peso_ideal_manual is not None
        else peso_ideal_calc
    )

    peso_excesso_calc = round(peso - peso_ideal, 2)
    peso_excesso = (
        float(avaliacao.peso_excesso_manual)
        if avaliacao.peso_excesso_manual is not None
        else peso_excesso_calc
    )

    imc_val = (
        float(avaliacao.imc_manual)
        if avaliacao.imc_manual is not None
        else float(avaliacao.imc)
    )
    rcq_val = (
        float(avaliacao.rcq_manual)
        if avaliacao.rcq_manual is not None
        else (float(avaliacao.rcq) if avaliacao.rcq is not None else None)
    )

    cores_salvas = avaliacao.cores_resultados if isinstance(avaliacao.cores_resultados, dict) else {}
    cores = {
        chave: _normalizar_hex(cores_salvas.get(chave), cor_padrao)
        for chave, cor_padrao in CORES_PADRAO_RESULTADOS.items()
    }

    return {
        'id': avaliacao.id,
        'gordura_atual_pct': round(pct_gordura, 2),
        'gordura_ideal_pct': round(gordura_ideal_pct, 2),
        'peso_atual': round(peso, 2),
        'massa_gorda_kg': round(massa_gorda, 2),
        'massa_gorda_pct': round((massa_gorda / peso * 100.0) if peso > 0 else pct_gordura, 1),
        'massa_magra_kg': round(massa_magra, 2),
        'massa_magra_pct': round((massa_magra / peso * 100.0) if peso > 0 else max(0.0, 100.0 - pct_gordura), 1),
        'peso_ideal': round(peso_ideal, 2),
        'peso_excesso': round(peso_excesso, 2),
        'imc': round(imc_val, 2),
        'rcq': round(rcq_val, 2) if rcq_val is not None else None,
        'cores': cores,
    }
