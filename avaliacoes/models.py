from django.db import models
from django.contrib.auth.models import User
from .utils_calculos import calcular_composicao_corporal


class PerfilUsuario(models.Model):
    TIPO_CHOICES = [
        ('SUPER_ADMIN', 'Super Admin'),
        ('PROFESSOR', 'Professor / Personal'),
        ('ALUNO', 'Aluno'),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='perfil')
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES)

    def __str__(self):
        return f"{self.user.username} ({self.get_tipo_display()})"


class Professor(models.Model):
    STATUS_CHOICES = [
        ('ATIVO', 'Ativo'),
        ('ATRASADO', 'Atrasado'),
        ('BLOQUEADO', 'Bloqueado'),
    ]
    usuario = models.OneToOneField(User, on_delete=models.CASCADE, related_name='professor')
    nome_studio = models.CharField(max_length=120)
    cref = models.CharField(max_length=30, blank=True)
    whatsapp = models.CharField(max_length=20, help_text="Ex: 5511999999999")
    valor_mensalidade = models.DecimalField(max_digits=8, decimal_places=2, default=79.90)
    dia_vencimento = models.PositiveIntegerField(default=10)
    chave_pix = models.CharField(max_length=150, blank=True)
    status_assinatura = models.CharField(max_length=15, choices=STATUS_CHOICES, default='ATIVO')
    criado_em = models.DateTimeField(auto_now_add=True)
    data_vencimento = models.DateField(null=True, blank=True)
    data_pagamento = models.DateField(null=True, blank=True)
    pix_pendente_confirmacao = models.BooleanField(default=False)
    pix_informado_em = models.DateTimeField(null=True, blank=True)
    pix_observacao = models.CharField(max_length=200, blank=True)
    pix_cobranca_chave = models.CharField(max_length=140, blank=True, default='')
    pix_cobranca_valor = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    pix_cobranca_payload = models.TextField(blank=True, default='')
    
    def __str__(self):
        return f"{self.nome_studio} ({self.usuario.get_full_name() or self.usuario.username})"


class Aluno(models.Model):
    SEXO_CHOICES = [('M', 'Masculino'), ('F', 'Feminino'), ('O', 'Outros')]
    OBJETIVO_CHOICES = [
        ('HIPERTROFIA', 'Hipertrofia'),
        ('EMAGRECIMENTO', 'Emagrecimento'),
        ('CONDICIONAMENTO', 'Condicionamento Físico'),
        ('SAUDE', 'Saúde e Qualidade de Vida'),
    ]
    professor = models.ForeignKey(Professor, on_delete=models.CASCADE, related_name='alunos')
    usuario = models.OneToOneField(User, on_delete=models.CASCADE, related_name='aluno')
    nome = models.CharField(max_length=120)
    data_nascimento = models.DateField()
    sexo = models.CharField(max_length=1, choices=SEXO_CHOICES, default='M')
    whatsapp = models.CharField(max_length=20, blank=True)
    objetivo = models.CharField(max_length=20, choices=OBJETIVO_CHOICES, default='HIPERTROFIA')
    peso_meta = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    gordura_meta = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nome

class AvaliacaoFisica(models.Model):
    aluno = models.ForeignKey(Aluno, on_delete=models.CASCADE, related_name='avaliacoes')
    data_avaliacao = models.DateField()

    # Dados Básicos e Perímetros (cm / kg / m)
    peso = models.DecimalField(max_digits=5, decimal_places=2)
    altura = models.DecimalField(max_digits=3, decimal_places=2, help_text="Ex: 1.75")
    torax = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    braco_direito = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    braco_esquerdo = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    antebraco_direito = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    antebraco_esquerdo = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    cintura = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    quadril = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    coxa_direita = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    coxa_esquerda = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    panturrilha_direita = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    panturrilha_esquerda = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)

    # Dobras Cutâneas (mm)
    peitoral = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    axilar_media = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    subescapular = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    tricipital = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    bicipital = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    suprailiaca = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    abdominal = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    coxa = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    panturrilha_dobra = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)

    # Resultados Calculados Automaticamente
    imc = models.DecimalField(max_digits=5, decimal_places=2, editable=False, default=0)
    rcq = models.DecimalField(max_digits=4, decimal_places=2, editable=False, default=0)
    percentual_gordura = models.DecimalField(max_digits=5, decimal_places=2, editable=False, default=0)
    massa_magra = models.DecimalField(max_digits=5, decimal_places=2, editable=False, default=0)
    massa_gorda = models.DecimalField(max_digits=5, decimal_places=2, editable=False, default=0)
    observacoes = models.TextField(blank=True)
    perimetro_abdominal = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)

    # Ajustes manuais nos resultados (sobrescrevem o cálculo automático se preenchidos)
    gordura_atual_manual = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    gordura_ideal_manual = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    massa_gorda_manual = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    massa_magra_manual = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    peso_ideal_manual = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    peso_excesso_manual = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    imc_manual = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    rcq_manual = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    cores_resultados = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['data_avaliacao', 'id']

    def save(self, *args, **kwargs):
        res = calcular_composicao_corporal(self)
        self.imc = res['imc']
        self.rcq = res['rcq']
        self.percentual_gordura = res['percentual_gordura']
        self.massa_magra = res['massa_magra']
        self.massa_gorda = res['massa_gorda']
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.aluno.nome} - {self.data_avaliacao.strftime('%d/%m/%Y')}"

class DicaTreino(models.Model):
    CATEGORIA_CHOICES = [
        ('TREINO', 'Sugestão de Treino'),
        ('NUTRICAO', 'Dica Nutricional'),
        ('MOBILIDADE', 'Mobilidade & Recuperação'),
    ]
    professor = models.ForeignKey(Professor, on_delete=models.CASCADE, related_name='dicas')
    aluno = models.ForeignKey(
        Aluno, on_delete=models.CASCADE, related_name='dicas_recebidas',
        null=True, blank=True, help_text="Deixe em branco para enviar a todos os seus alunos"
    )
    titulo = models.CharField(max_length=120)
    categoria = models.CharField(max_length=20, choices=CATEGORIA_CHOICES, default='TREINO')
    conteudo = models.TextField()
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em']

    def __str__(self):
        return self.titulo