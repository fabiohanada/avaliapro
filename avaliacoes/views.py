import json
from datetime import date
from urllib.parse import quote
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST
from .models import Aluno, AvaliacaoFisica, DicaTreino, PerfilUsuario, Professor
from .utils_calculos import (
    CORES_PADRAO_RESULTADOS,
    calcular_idade,
    calcular_metricas_ideais,
    gerar_insights_automaticos,
)
from .utils_pix import gerar_pix_copia_e_cola

STATUS_SUPER_ADMIN_PERMITIDOS = ('ATIVO', 'BLOQUEADO')


def _get_perfil(user):
    perfil, _ = PerfilUsuario.objects.get_or_create(
        user=user,
        defaults={'tipo': 'SUPER_ADMIN' if user.is_superuser else 'ALUNO'}
    )
    if user.is_superuser and perfil.tipo != 'SUPER_ADMIN':
        perfil.tipo = 'SUPER_ADMIN'
        perfil.save()
    return perfil


def _eh_super_admin(user):
    return user.is_superuser or _get_perfil(user).tipo == 'SUPER_ADMIN'


def _professor_esta_bloqueado(professor):
    return professor.status_assinatura == 'BLOQUEADO'


def _redirecionar_se_bloqueado(request, professor):
    if _professor_esta_bloqueado(professor):
        messages.error(
            request,
            f'A assinatura do studio "{professor.nome_studio}" está bloqueada. Somente a área financeira está liberada para pagamento.'
        )
        return redirect('painel_professor')
    return None


def _calcular_vencimento_exibido(professor, hoje):
    if professor.data_vencimento:
        return professor.data_vencimento
    dia = min(max(1, professor.dia_vencimento or 10), 28)
    if hoje.day <= dia:
        return date(hoje.year, hoje.month, dia)
    prox_mes = hoje.month + 1 if hoje.month < 12 else 1
    prox_ano = hoje.year if hoje.month < 12 else hoje.year + 1
    return date(prox_ano, prox_mes, dia)


def _obter_pix_professor(professor):
    payload_salvo = (getattr(professor, 'pix_cobranca_payload', '') or '').strip()
    valor_salvo = getattr(professor, 'pix_cobranca_valor', None)
    chave_salva = (getattr(professor, 'pix_cobranca_chave', '') or professor.chave_pix or '').strip()

    valor_exibido = valor_salvo if valor_salvo is not None else professor.valor_mensalidade

    if payload_salvo:
        return payload_salvo, valor_exibido

    if chave_salva:
        payload_gerado = gerar_pix_copia_e_cola(
            chave_pix=chave_salva,
            valor=valor_exibido,
            nome_recebedor='AVALIAPRO',
            cidade='POA',
            txid=f"PROF{professor.id}",
        )
        return payload_gerado, valor_exibido

    return '', valor_exibido


def login_view(request):
    if request.user.is_authenticated:
        return redirect('redirecionar_usuario')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('redirecionar_usuario')
        messages.error(request, 'Usuário ou senha inválidos.')

    return render(request, 'avaliacoes/login.html')


@login_required
def logout_view(request):
    logout(request)
    return redirect('login')


@login_required
def redirecionar_usuario(request):
    perfil = _get_perfil(request.user)
    if perfil.tipo == 'SUPER_ADMIN':
        return redirect('super_admin')
    if perfil.tipo == 'PROFESSOR':
        get_object_or_404(Professor, usuario=request.user)
        return redirect('painel_professor')
    return redirect('portal_aluno')


@login_required
def super_admin_view(request):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'SUPER_ADMIN':
        return redirect('redirecionar_usuario')

    if request.method == 'POST':
        acao = request.POST.get('acao')
        if acao == 'criar_professor':
            nome_completo = request.POST.get('nome', '').strip()
            username = request.POST.get('username', '').strip() or slugify(nome_completo)
            senha = request.POST.get('password', '').strip() or 'Avalia@123'
            nome_studio = request.POST.get('nome_studio', '').strip()
            cref = request.POST.get('cref', '').strip()
            whatsapp = ''.join(filter(str.isdigit, request.POST.get('whatsapp', '')))
            valor = request.POST.get('valor_mensalidade', '79.90')
            dia_venc = int(request.POST.get('dia_vencimento', '10') or 10)
            chave_pix = request.POST.get('chave_pix', '').strip()
            data_venc_str = request.POST.get('data_vencimento', '').strip()
            data_venc = date.fromisoformat(data_venc_str) if data_venc_str else None

            if User.objects.filter(username=username).exists():
                messages.error(request, f'O usuário "{username}" já existe.')
            else:
                partes = nome_completo.split(' ', 1)
                user_prof = User.objects.create_user(
                    username=username,
                    password=senha,
                    first_name=partes[0],
                    last_name=partes[1] if len(partes) > 1 else '',
                )
                PerfilUsuario.objects.create(user=user_prof, tipo='PROFESSOR')
                Professor.objects.create(
                    usuario=user_prof,
                    nome_studio=nome_studio or f"Studio {nome_completo}",
                    cref=cref,
                    whatsapp=whatsapp,
                    valor_mensalidade=valor,
                    dia_vencimento=dia_venc,
                    data_vencimento=data_venc,
                    chave_pix=chave_pix,
                    status_assinatura='ATIVO',
                )
                messages.success(request, f'Professor "{nome_completo}" cadastrado com sucesso.')
            return redirect('super_admin')

        elif acao == 'salvar_qr_pix':
            prof_id = request.POST.get('professor_id')
            prof = get_object_or_404(Professor, id=prof_id)

            chave_qr = request.POST.get('pix_chave', '').strip()
            valor_qr_str = request.POST.get('pix_valor', '').strip().replace(',', '.')

            valor_qr = None
            if valor_qr_str:
                try:
                    val_tmp = float(valor_qr_str)
                    if val_tmp > 0:
                        valor_qr = round(val_tmp, 2)
                except ValueError:
                    valor_qr = None

            if chave_qr:
                prof.chave_pix = chave_qr
                payload_gerado = gerar_pix_copia_e_cola(
                    chave_pix=chave_qr,
                    valor=valor_qr if valor_qr is not None else prof.valor_mensalidade,
                    nome_recebedor='AVALIAPRO',
                    cidade='POA',
                    txid=f"PROF{prof.id}",
                )
            else:
                payload_gerado = ''

            campos_update = ['chave_pix']
            if hasattr(prof, 'pix_cobranca_chave'):
                prof.pix_cobranca_chave = chave_qr
                campos_update.append('pix_cobranca_chave')
            if hasattr(prof, 'pix_cobranca_valor'):
                prof.pix_cobranca_valor = valor_qr
                campos_update.append('pix_cobranca_valor')
            if hasattr(prof, 'pix_cobranca_payload'):
                prof.pix_cobranca_payload = payload_gerado
                campos_update.append('pix_cobranca_payload')

            prof.save(update_fields=campos_update)
            messages.success(request, f'QR Code Pix enviado para o painel de {prof.nome_studio}!')
            return redirect('super_admin')

        elif acao == 'atualizar_status':
            prof_id = request.POST.get('professor_id')
            novo_status = request.POST.get('status_assinatura')
            prof = get_object_or_404(Professor, id=prof_id)
            if novo_status in STATUS_SUPER_ADMIN_PERMITIDOS:
                prof.status_assinatura = novo_status
                if novo_status == 'ATIVO':
                    prof.pix_pendente_confirmacao = False
                prof.save()
                messages.success(
                    request,
                    f'Status de {prof.nome_studio} atualizado para {prof.get_status_assinatura_display()}.'
                )
            return redirect('super_admin')

        elif acao == 'atualizar_financeiro_professor':
            prof_id = request.POST.get('professor_id')
            prof = get_object_or_404(Professor, id=prof_id)

            novo_status = request.POST.get('status_assinatura')
            if novo_status in STATUS_SUPER_ADMIN_PERMITIDOS:
                prof.status_assinatura = novo_status
                if novo_status == 'ATIVO':
                    prof.pix_pendente_confirmacao = False

            valor_str = request.POST.get('valor_mensalidade', '').strip().replace(',', '.')
            if valor_str:
                prof.valor_mensalidade = float(valor_str)

            venc_str = request.POST.get('data_vencimento', '').strip()
            prof.data_vencimento = date.fromisoformat(venc_str) if venc_str else None

            if request.POST.get('marcar_recebido') == '1':
                pag_str = request.POST.get('data_pagamento', '').strip()
                prof.data_pagamento = date.fromisoformat(pag_str) if pag_str else date.today()
                prof.status_assinatura = 'ATIVO'
                prof.pix_pendente_confirmacao = False

            prof.save()
            messages.success(request, f'Financeiro de {prof.nome_studio} atualizado!')
            return redirect('super_admin')

        elif acao == 'confirmar_pix':
            prof_id = request.POST.get('professor_id')
            prof = get_object_or_404(Professor, id=prof_id)
            prof.data_pagamento = date.today()
            prof.status_assinatura = 'ATIVO'
            prof.pix_pendente_confirmacao = False
            prof.save()
            messages.success(request, f'Pagamento Pix de {prof.nome_studio} confirmado!')
            return redirect('super_admin')

    hoje = date.today()
    professores = list(Professor.objects.select_related('usuario').order_by('-criado_em'))
    ativos_count = sum(1 for p in professores if p.status_assinatura == 'ATIVO')
    bloqueados_count = sum(1 for p in professores if p.status_assinatura == 'BLOQUEADO')
    receita_prevista = sum(
        float(p.valor_mensalidade or 0)
        for p in professores
        if p.status_assinatura != 'BLOQUEADO'
    )
    receita_recebida = sum(
        float(p.valor_mensalidade or 0)
        for p in professores
        if p.data_pagamento and p.data_pagamento.year == hoje.year and p.data_pagamento.month == hoje.month
    )
    pix_pendentes = [p for p in professores if p.pix_pendente_confirmacao]

    for p in professores:
        p.vencimento_exibido = _calcular_vencimento_exibido(p, hoje)
        p.pix_copia_e_cola, p.pix_valor_exibido = _obter_pix_professor(p)
        fone = p.whatsapp if p.whatsapp.startswith('55') else f"55{p.whatsapp}"
        msg = (
            f"Olá {p.usuario.first_name or p.nome_studio}, lembrete da mensalidade da plataforma "
            f"de Avaliação Física (R$ {p.valor_mensalidade:.2f}, venc. {p.vencimento_exibido.strftime('%d/%m/%Y')}). "
            f"Chave Pix: {p.chave_pix or 'solicite ao suporte'}."
        )
        p.wa_link = f"https://wa.me/{fone}?text={quote(msg)}" if p.whatsapp else ""

    context = {
        'professores': professores,
        'ativos_count': ativos_count,
        'bloqueados_count': bloqueados_count,
        'receita_prevista': round(receita_prevista, 2),
        'receita_recebida': round(receita_recebida, 2),
        'pix_pendentes': pix_pendentes,
    }
    return render(request, 'avaliacoes/super_admin.html', context)


@login_required
def editar_professor_admin_view(request, professor_id):
    if not _eh_super_admin(request.user):
        return redirect('redirecionar_usuario')

    prof = get_object_or_404(Professor, id=professor_id)

    if request.method == 'POST':
        nome = request.POST.get('nome', '').strip()
        nome_studio = request.POST.get('nome_studio', '').strip()
        cref = request.POST.get('cref', '').strip()
        whatsapp = ''.join(filter(str.isdigit, request.POST.get('whatsapp', '')))
        chave_pix = request.POST.get('chave_pix', '').strip()
        valor_mensalidade = request.POST.get('valor_mensalidade', '').strip().replace(',', '.')
        status = request.POST.get('status_assinatura', prof.status_assinatura).strip().upper()
        data_venc = request.POST.get('data_vencimento', '').strip()

        if nome and prof.usuario:
            partes = nome.split(' ', 1)
            prof.usuario.first_name = partes[0]
            prof.usuario.last_name = partes[1] if len(partes) > 1 else ''
            prof.usuario.save(update_fields=['first_name', 'last_name'])

        if nome_studio:
            prof.nome_studio = nome_studio
        prof.cref = cref
        prof.whatsapp = whatsapp
        prof.chave_pix = chave_pix
        if status in STATUS_SUPER_ADMIN_PERMITIDOS:
            prof.status_assinatura = status
            if status == 'ATIVO':
                prof.pix_pendente_confirmacao = False
        prof.data_vencimento = date.fromisoformat(data_venc) if data_venc else None
        if valor_mensalidade:
            try:
                prof.valor_mensalidade = float(valor_mensalidade)
            except ValueError:
                messages.warning(request, 'Mensalidade inválida; mantido o valor anterior.')

        prof.save()
        messages.success(request, f'Professor "{prof.nome_studio}" atualizado!')
        return redirect('super_admin')

    return render(request, 'avaliacoes/form_professor_admin_editar.html', {
        'prof': prof,
    })


@login_required
@require_POST
def excluir_professor_admin_view(request, professor_id):
    if not _eh_super_admin(request.user):
        return redirect('redirecionar_usuario')

    prof = get_object_or_404(Professor, id=professor_id)
    nome_studio = prof.nome_studio
    usuario = prof.usuario

    with transaction.atomic():
        prof.delete()
        if usuario and not usuario.is_superuser:
            usuario.delete()

    messages.success(request, f'Professor "{nome_studio}" excluído.')
    return redirect('super_admin')


@login_required
def editar_perfil_professor_view(request):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'PROFESSOR':
        return redirect('redirecionar_usuario')

    professor = get_object_or_404(Professor, usuario=request.user)

    if request.method == 'POST':
        nome = request.POST.get('nome', '').strip()
        nome_studio = request.POST.get('nome_studio', '').strip()
        cref = request.POST.get('cref', '').strip()
        whatsapp = ''.join(filter(str.isdigit, request.POST.get('whatsapp', '')))
        chave_pix = request.POST.get('chave_pix', '').strip()

        if nome:
            partes = nome.split(' ', 1)
            request.user.first_name = partes[0]
            request.user.last_name = partes[1] if len(partes) > 1 else ''
            request.user.save(update_fields=['first_name', 'last_name'])

        if nome_studio:
            professor.nome_studio = nome_studio
        professor.cref = cref
        professor.whatsapp = whatsapp
        professor.chave_pix = chave_pix
        professor.save()

        messages.success(request, 'Dados do studio atualizados!')
        return redirect('painel_professor')

    return render(request, 'avaliacoes/form_perfil_professor.html', {
        'professor': professor,
    })


@login_required
def painel_professor_view(request):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'PROFESSOR':
        return redirect('redirecionar_usuario')

    professor = get_object_or_404(Professor, usuario=request.user)
    assinatura_bloqueada = _professor_esta_bloqueado(professor)

    if request.method == 'POST':
        acao = request.POST.get('acao')

        if assinatura_bloqueada and acao != 'informar_pix':
            messages.error(
                request,
                'Acesso bloqueado por pendência na assinatura. Apenas a área financeira está disponível para pagamento.'
            )
            return redirect('painel_professor')

        if acao == 'criar_aluno':
            nome = request.POST.get('nome', '').strip()
            username = request.POST.get('username', '').strip() or slugify(nome)
            senha = request.POST.get('password', '').strip() or 'Aluno@123'
            data_nasc = request.POST.get('data_nascimento')
            sexo = request.POST.get('sexo', 'M').strip().upper()
            if sexo not in ('M', 'F', 'O'):
                sexo = 'M'
            whatsapp = ''.join(filter(str.isdigit, request.POST.get('whatsapp', '')))
            objetivo = request.POST.get('objetivo', 'HIPERTROFIA')
            peso_meta = request.POST.get('peso_meta') or None
            gordura_meta = request.POST.get('gordura_meta') or None

            base_user = username
            contador = 1
            while User.objects.filter(username=username).exists():
                username = f"{base_user}{contador}"
                contador += 1

            user_aluno = User.objects.create_user(username=username, password=senha, first_name=nome)
            PerfilUsuario.objects.create(user=user_aluno, tipo='ALUNO')
            Aluno.objects.create(
                professor=professor,
                usuario=user_aluno,
                nome=nome,
                data_nascimento=data_nasc,
                sexo=sexo,
                whatsapp=whatsapp,
                objetivo=objetivo,
                peso_meta=peso_meta,
                gordura_meta=gordura_meta,
            )
            messages.success(request, f'Aluno "{nome}" cadastrado (login: {username} / senha: {senha}).')
            return redirect('painel_professor')

        elif acao == 'criar_dica':
            titulo = request.POST.get('titulo', '').strip()
            categoria = request.POST.get('categoria', 'TREINO')
            conteudo = request.POST.get('conteudo', '').strip()
            aluno_id = request.POST.get('aluno_id')
            aluno_alvo = Aluno.objects.filter(id=aluno_id, professor=professor).first() if aluno_id else None

            DicaTreino.objects.create(
                professor=professor,
                aluno=aluno_alvo,
                titulo=titulo,
                categoria=categoria,
                conteudo=conteudo,
            )
            messages.success(request, 'Orientação/dica publicada para o aluno.')
            return redirect('painel_professor')

        elif acao == 'informar_pix':
            obs = request.POST.get('pix_observacao', '').strip()[:200]
            professor.pix_pendente_confirmacao = True
            professor.pix_informado_em = timezone.now()
            professor.pix_observacao = obs
            professor.save()
            messages.success(request, 'Aviso de pagamento Pix enviado ao administrador! Aguarde a confirmação.')
            return redirect('painel_professor')

    hoje = date.today()
    vencimento_exibido = _calcular_vencimento_exibido(professor, hoje)
    pix_payload, pix_valor_exibido = _obter_pix_professor(professor)

    if assinatura_bloqueada:
        context = {
            'professor': professor,
            'assinatura_bloqueada': True,
            'alunos': [],
            'dicas': [],
            'total_alunos': 0,
            'avaliacoes_mes': 0,
            'pendentes_reavaliacao': 0,
            'vencimento_exibido': vencimento_exibido,
            'pix_copia_e_cola': pix_payload,
            'pix_valor_exibido': pix_valor_exibido,
        }
        return render(request, 'avaliacoes/painel_professor.html', context)

    alunos = list(Aluno.objects.filter(professor=professor, ativo=True).prefetch_related('avaliacoes').order_by('nome'))
    avaliacoes_mes = 0

    for aluno in alunos:
        av_lista = list(aluno.avaliacoes.all().order_by('-data_avaliacao', '-id'))
        aluno.lista_avaliacoes = av_lista
        ultima = av_lista[0] if av_lista else None
        aluno.ultima_avaliacao = ultima
        aluno.total_avaliacoes = len(av_lista)
        avaliacoes_mes += sum(
            1 for a in av_lista
            if a.data_avaliacao.year == hoje.year and a.data_avaliacao.month == hoje.month
        )
        if ultima:
            dias = (hoje - ultima.data_avaliacao).days
            aluno.precisa_reavaliar = dias >= 45
        else:
            aluno.precisa_reavaliar = True

    dicas = DicaTreino.objects.filter(professor=professor)[:8]

    context = {
        'professor': professor,
        'assinatura_bloqueada': False,
        'alunos': alunos,
        'dicas': dicas,
        'total_alunos': len(alunos),
        'avaliacoes_mes': avaliacoes_mes,
        'pendentes_reavaliacao': sum(1 for a in alunos if a.precisa_reavaliar),
        'vencimento_exibido': vencimento_exibido,
        'pix_copia_e_cola': pix_payload,
        'pix_valor_exibido': pix_valor_exibido,
    }
    return render(request, 'avaliacoes/painel_professor.html', context)


@login_required
def editar_aluno_view(request, aluno_id):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'PROFESSOR':
        return redirect('redirecionar_usuario')

    professor = get_object_or_404(Professor, usuario=request.user)
    resp_bloqueio = _redirecionar_se_bloqueado(request, professor)
    if resp_bloqueio:
        return resp_bloqueio

    aluno = get_object_or_404(Aluno, id=aluno_id, professor=professor)

    if request.method == 'POST':
        nome = request.POST.get('nome', '').strip()
        data_nasc = request.POST.get('data_nascimento', '').strip()
        sexo = request.POST.get('sexo', 'M').strip().upper()
        objetivo = request.POST.get('objetivo', 'HIPERTROFIA').strip().upper()
        peso_meta = request.POST.get('peso_meta', '').strip().replace(',', '.')
        gordura_meta = request.POST.get('gordura_meta', '').strip().replace(',', '.')
        whatsapp = ''.join(filter(str.isdigit, request.POST.get('whatsapp', '')))

        if nome:
            aluno.nome = nome
        if data_nasc:
            aluno.data_nascimento = data_nasc
        if sexo in ('M', 'F', 'O'):
            aluno.sexo = sexo
        if objetivo:
            aluno.objetivo = objetivo
        aluno.whatsapp = whatsapp

        if peso_meta:
            try:
                aluno.peso_meta = float(peso_meta)
            except ValueError:
                messages.warning(request, 'Meta de peso inválida; mantida a anterior.')
        else:
            aluno.peso_meta = None

        if gordura_meta:
            try:
                aluno.gordura_meta = float(gordura_meta)
            except ValueError:
                messages.warning(request, 'Meta de gordura inválida; mantida a anterior.')
        else:
            aluno.gordura_meta = None

        aluno.save()
        messages.success(request, f'Dados de {aluno.nome} atualizados!')
        return redirect('painel_professor')

    return render(request, 'avaliacoes/form_aluno_editar.html', {
        'professor': professor,
        'aluno': aluno,
    })


@login_required
@require_POST
def excluir_aluno_view(request, aluno_id):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'PROFESSOR':
        return redirect('redirecionar_usuario')

    professor = get_object_or_404(Professor, usuario=request.user)
    resp_bloqueio = _redirecionar_se_bloqueado(request, professor)
    if resp_bloqueio:
        return resp_bloqueio

    aluno = get_object_or_404(Aluno, id=aluno_id, professor=professor)
    nome_aluno = aluno.nome
    usuario_aluno = aluno.usuario

    with transaction.atomic():
        aluno.delete()
        if usuario_aluno and not usuario_aluno.is_superuser:
            usuario_aluno.delete()

    messages.success(request, f'Aluno "{nome_aluno}" excluído.')
    return redirect('painel_professor')


def _preencher_avaliacao_com_post(avaliacao, post_data):
    def _num(campo):
        val = post_data.get(campo, '').strip().replace(',', '.')
        return float(val) if val else None

    avaliacao.data_avaliacao = post_data.get('data_avaliacao') or (
        avaliacao.data_avaliacao.isoformat() if avaliacao.data_avaliacao else date.today().isoformat()
    )
    avaliacao.peso = _num('peso') or (float(avaliacao.peso) if avaliacao.peso else 70.0)
    avaliacao.altura = _num('altura') or (float(avaliacao.altura) if avaliacao.altura else 1.70)
    avaliacao.torax = _num('torax')
    avaliacao.braco_direito = _num('braco_direito')
    avaliacao.braco_esquerdo = _num('braco_esquerdo')
    avaliacao.antebraco_direito = _num('antebraco_direito')
    avaliacao.antebraco_esquerdo = _num('antebraco_esquerdo')
    avaliacao.perimetro_abdominal = _num('perimetro_abdominal')
    avaliacao.cintura = _num('cintura')
    avaliacao.quadril = _num('quadril')
    avaliacao.coxa_direita = _num('coxa_direita')
    avaliacao.coxa_esquerda = _num('coxa_esquerda')
    avaliacao.panturrilha_direita = _num('panturrilha_direita')
    avaliacao.panturrilha_esquerda = _num('panturrilha_esquerda')
    avaliacao.peitoral = _num('peitoral')
    avaliacao.axilar_media = _num('axilar_media')
    avaliacao.subescapular = _num('subescapular')
    avaliacao.tricipital = _num('tricipital')
    avaliacao.bicipital = _num('bicipital')
    avaliacao.suprailiaca = _num('suprailiaca')
    avaliacao.abdominal = _num('abdominal')
    avaliacao.coxa = _num('coxa')
    avaliacao.panturrilha_dobra = _num('panturrilha_dobra')
    avaliacao.observacoes = post_data.get('observacoes', '').strip()
    return avaliacao


@login_required
def editar_avaliacao_view(request, avaliacao_id):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'PROFESSOR':
        return redirect('redirecionar_usuario')

    professor = get_object_or_404(Professor, usuario=request.user)
    resp_bloqueio = _redirecionar_se_bloqueado(request, professor)
    if resp_bloqueio:
        return resp_bloqueio

    avaliacao = get_object_or_404(AvaliacaoFisica, id=avaliacao_id, aluno__professor=professor)
    aluno = avaliacao.aluno

    if request.method == 'POST':
        _preencher_avaliacao_com_post(avaliacao, request.POST)
        avaliacao.save()
        avaliacao.refresh_from_db()
        messages.success(request, f'Avaliação de {avaliacao.data_avaliacao.strftime("%d/%m/%Y")} atualizada!')
        return redirect('painel_professor')

    context = {
        'professor': professor,
        'aluno': aluno,
        'idade': calcular_idade(aluno.data_nascimento),
        'avaliacao': avaliacao,
        'ultima': avaliacao,
        'editando': True,
        'hoje_iso': avaliacao.data_avaliacao.isoformat(),
    }
    return render(request, 'avaliacoes/form_avaliacao.html', context)


@login_required
def excluir_avaliacao_view(request, avaliacao_id):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'PROFESSOR':
        return redirect('redirecionar_usuario')

    professor = get_object_or_404(Professor, usuario=request.user)
    resp_bloqueio = _redirecionar_se_bloqueado(request, professor)
    if resp_bloqueio:
        return resp_bloqueio

    avaliacao = get_object_or_404(AvaliacaoFisica, id=avaliacao_id, aluno__professor=professor)

    if request.method == 'POST':
        data_fmt = avaliacao.data_avaliacao.strftime('%d/%m/%Y')
        nome_aluno = avaliacao.aluno.nome
        avaliacao.delete()
        messages.success(request, f'Avaliação de {nome_aluno} ({data_fmt}) excluída.')

    next_url = request.POST.get('next') or 'painel_professor'
    return redirect(next_url)


@login_required
def nova_avaliacao_view(request, aluno_id):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'PROFESSOR':
        return redirect('redirecionar_usuario')

    professor = get_object_or_404(Professor, usuario=request.user)
    resp_bloqueio = _redirecionar_se_bloqueado(request, professor)
    if resp_bloqueio:
        return resp_bloqueio

    aluno = get_object_or_404(Aluno, id=aluno_id, professor=professor)

    if request.method == 'POST':
        avaliacao = AvaliacaoFisica(aluno=aluno)
        _preencher_avaliacao_com_post(avaliacao, request.POST)
        avaliacao.save()
        messages.success(request, 'Avaliação física salva e indicadores calculados!')
        return redirect('ver_aluno_dashboard', aluno_id=aluno.id)

    ultima = aluno.avaliacoes.order_by('-data_avaliacao', '-id').first()
    context = {
        'professor': professor,
        'aluno': aluno,
        'idade': calcular_idade(aluno.data_nascimento),
        'avaliacao': None,
        'editando': False,
        'ultima': ultima,
        'hoje_iso': date.today().isoformat(),
    }
    return render(request, 'avaliacoes/form_avaliacao.html', context)


def _montar_contexto_dashboard(aluno, modo_professor=False):
    avaliacoes = list(aluno.avaliacoes.all().order_by('data_avaliacao', 'id'))
    ultima = avaliacoes[-1] if avaliacoes else None
    anterior = avaliacoes[-2] if len(avaliacoes) >= 2 else None
    primeira = avaliacoes[0] if avaliacoes else None

    deltas = {'peso': None, 'gordura': None, 'massa_magra': None}
    if ultima and anterior:
        deltas['peso'] = round(float(ultima.peso) - float(anterior.peso), 2)
        deltas['gordura'] = round(float(ultima.percentual_gordura) - float(anterior.percentual_gordura), 2)
        deltas['massa_magra'] = round(float(ultima.massa_magra) - float(anterior.massa_magra), 2)

    chart_linha = {
        'labels': [a.data_avaliacao.strftime('%d/%m/%y') for a in avaliacoes],
        'peso': [float(a.peso) for a in avaliacoes],
        'gordura': [float(a.percentual_gordura) for a in avaliacoes],
        'massa_magra': [float(a.massa_magra) for a in avaliacoes],
    }

    if ultima:
        chart_rosca = {
            'massa_magra': float(ultima.massa_magra),
            'massa_gorda': float(ultima.massa_gorda),
            'pct_magra': round(100 - float(ultima.percentual_gordura), 1),
            'pct_gorda': float(ultima.percentual_gordura),
        }
    else:
        chart_rosca = {'massa_magra': 0, 'massa_gorda': 0, 'pct_magra': 0, 'pct_gorda': 0}

    medidas_labels = ['Tórax', 'Cintura', 'Quadril', 'Braço D', 'Coxa D', 'Panturrilha D']

    def _extrair_medidas(av):
        if not av:
            return [0, 0, 0, 0, 0, 0]
        return [
            float(av.torax or 0),
            float(av.cintura or 0),
            float(av.quadril or 0),
            float(av.braco_direito or 0),
            float(av.coxa_direita or 0),
            float(av.panturrilha_direita or 0),
        ]

    chart_radar = {
        'labels': medidas_labels,
        'inicial': _extrair_medidas(primeira),
        'atual': _extrair_medidas(ultima),
    }

    labels_hist = [a.data_avaliacao.strftime('%d/%m/%y') for a in avaliacoes]
    series_menu = {
        'peso_atual': [],
        'imc': [],
        'gordura_atual': [],
        'gordura_ideal': [],
        'massa_gorda': [],
        'massa_magra': [],
        'peso_ideal': [],
        'peso_excesso': [],
    }
    resultados_avaliacoes = []

    for a in avaliacoes:
        m = calcular_metricas_ideais(a)
        m['data_fmt'] = a.data_avaliacao.strftime('%d/%m/%Y')
        resultados_avaliacoes.append(m)
        series_menu['peso_atual'].append(m['peso_atual'])
        series_menu['imc'].append(m['imc'])
        series_menu['gordura_atual'].append(m['gordura_atual_pct'])
        series_menu['gordura_ideal'].append(m['gordura_ideal_pct'])
        series_menu['massa_gorda'].append(m['massa_gorda_kg'])
        series_menu['massa_magra'].append(m['massa_magra_kg'])
        series_menu['peso_ideal'].append(m['peso_ideal'])
        series_menu['peso_excesso'].append(m['peso_excesso'])

    cores_resultados = (
        resultados_avaliacoes[-1]['cores']
        if resultados_avaliacoes
        else CORES_PADRAO_RESULTADOS
    )

    chart_menu = {
        'labels': labels_hist,
        'series': series_menu,
    }
    metricas_ideais = calcular_metricas_ideais(ultima) if ultima else None

    progresso_meta_pct = None
    if ultima and aluno.peso_meta and primeira and float(aluno.peso_meta) != float(primeira.peso):
        total_alvo = abs(float(aluno.peso_meta) - float(primeira.peso))
        alcancado = abs(float(ultima.peso) - float(primeira.peso))
        progresso_meta_pct = max(0, min(100, round((alcancado / total_alvo) * 100)))

    dicas_personalizadas = DicaTreino.objects.filter(professor=aluno.professor).filter(
        Q(aluno=aluno) | Q(aluno__isnull=True)
    )[:6]

    insights_auto = gerar_insights_automaticos(aluno, ultima)

    fone_prof = ''.join(filter(str.isdigit, aluno.professor.whatsapp or ''))
    if fone_prof and not fone_prof.startswith('55'):
        fone_prof = f"55{fone_prof}"
    msg_prof = f"Olá Prof. {aluno.professor.usuario.first_name or aluno.professor.nome_studio}, gostaria de tirar uma dúvida sobre minha avaliação física e treino!"
    wa_professor = f"https://wa.me/{fone_prof}?text={quote(msg_prof)}" if fone_prof else ""

    return {
        'aluno': aluno,
        'professor': aluno.professor,
        'idade': calcular_idade(aluno.data_nascimento),
        'modo_professor': modo_professor,
        'avaliacoes': list(reversed(avaliacoes)),
        'avaliacoes_cronologicas': avaliacoes,
        'total_avaliacoes': len(avaliacoes),
        'ultima': ultima,
        'deltas': deltas,
        'progresso_meta_pct': progresso_meta_pct,
        'insights_auto': insights_auto,
        'dicas_personalizadas': dicas_personalizadas,
        'wa_professor': wa_professor,
        'metricas_ideais': metricas_ideais,
        'resultados_avaliacoes': resultados_avaliacoes,
        'cores_resultados': cores_resultados,
        'chart_menu_data': chart_menu,
        'chart_linha_json': json.dumps(chart_linha),
        'chart_rosca_json': json.dumps(chart_rosca),
        'chart_radar_json': json.dumps(chart_radar),
    }


@login_required
def ver_aluno_dashboard_view(request, aluno_id):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'PROFESSOR':
        return redirect('redirecionar_usuario')

    professor = get_object_or_404(Professor, usuario=request.user)
    resp_bloqueio = _redirecionar_se_bloqueado(request, professor)
    if resp_bloqueio:
        return resp_bloqueio

    aluno = get_object_or_404(Aluno, id=aluno_id, professor=professor)

    if request.method == 'POST' and request.POST.get('acao') == 'salvar_resultados_pollock':
        def _dec(campo):
            val = request.POST.get(campo, '').strip().replace(',', '.')
            return float(val) if val != '' else None

        for av in aluno.avaliacoes.all():
            av.gordura_atual_manual = _dec(f'gordura_atual_{av.id}')
            av.gordura_ideal_manual = _dec(f'gordura_ideal_{av.id}')
            peso_digitado = _dec(f'peso_atual_{av.id}')
            if peso_digitado is not None:
                av.peso = peso_digitado
            av.massa_gorda_manual = _dec(f'massa_gorda_{av.id}')
            av.massa_magra_manual = _dec(f'massa_magra_{av.id}')
            av.peso_ideal_manual = _dec(f'peso_ideal_{av.id}')
            av.peso_excesso_manual = _dec(f'peso_excesso_{av.id}')
            av.imc_manual = _dec(f'imc_{av.id}')
            av.rcq_manual = _dec(f'rcq_{av.id}')

            cores_av = dict(av.cores_resultados) if isinstance(av.cores_resultados, dict) else {}
            for chave, cor_padrao in CORES_PADRAO_RESULTADOS.items():
                cor_post = (
                    request.POST.get(f'cor_{chave}_{av.id}')
                    or request.POST.get(f'cor_{chave}')
                    or cores_av.get(chave)
                    or cor_padrao
                ).strip().lower()
                if cor_post.startswith('#') and len(cor_post) == 7:
                    cores_av[chave] = cor_post

            av.cores_resultados = cores_av
            av.save()

        messages.success(request, 'Resultados e cores individuais salvos com sucesso!')
        return redirect('ver_aluno_dashboard', aluno_id=aluno.id)

    context = _montar_contexto_dashboard(aluno, modo_professor=True)
    return render(request, 'avaliacoes/dashboard_aluno.html', context)


@login_required
def portal_aluno_view(request):
    perfil = _get_perfil(request.user)
    if perfil.tipo != 'ALUNO':
        return redirect('redirecionar_usuario')
    aluno = get_object_or_404(Aluno, usuario=request.user)
    context = _montar_contexto_dashboard(aluno, modo_professor=False)
    return render(request, 'avaliacoes/dashboard_aluno.html', context)
