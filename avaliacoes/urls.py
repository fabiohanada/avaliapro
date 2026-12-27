from django.urls import path
from . import views

urlpatterns = [
    path('', views.login_view, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('redirecionar/', views.redirecionar_usuario, name='redirecionar_usuario'),

    # Super Admin
    path('super-admin/', views.super_admin_view, name='super_admin'),
    path('super-admin/professor/<int:professor_id>/editar/', views.editar_professor_admin_view, name='editar_professor_admin'),
    path('super-admin/professor/<int:professor_id>/excluir/', views.excluir_professor_admin_view, name='excluir_professor_admin'),

    # Professor — painel e perfil/studio
    path('painel/', views.painel_professor_view, name='painel_professor'),
    path('painel/perfil/editar/', views.editar_perfil_professor_view, name='editar_perfil_professor'),

    # Professor — alunos
    path('painel/aluno/<int:aluno_id>/', views.ver_aluno_dashboard_view, name='ver_aluno_dashboard'),
    path('painel/aluno/<int:aluno_id>/editar/', views.editar_aluno_view, name='editar_aluno'),
    path('painel/aluno/<int:aluno_id>/excluir/', views.excluir_aluno_view, name='excluir_aluno'),
    path('painel/aluno/<int:aluno_id>/avaliar/', views.nova_avaliacao_view, name='nova_avaliacao'),

    # Professor — avaliações
    path('painel/avaliacao/<int:avaliacao_id>/editar/', views.editar_avaliacao_view, name='editar_avaliacao'),
    path('painel/avaliacao/<int:avaliacao_id>/excluir/', views.excluir_avaliacao_view, name='excluir_avaliacao'),

    # Aluno
    path('meu-desempenho/', views.portal_aluno_view, name='portal_aluno'),
]
