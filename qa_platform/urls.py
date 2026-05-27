from django.urls import path
from . import views
from .view import asset_view, case_view, bug_view, risk_view, script_view, data_view, analysis_view
from django.views.generic import TemplateView

urlpatterns = [
    # ==================== 页面路由 ====================
    path('', TemplateView.as_view(template_name='cases/list.html', extra_context={'active_page': 'cases'}), name='home'),
    
    # 测试用例页面
    path('cases/', TemplateView.as_view(template_name='cases/list.html', extra_context={'active_page': 'cases'}), name='cases-page'),
    
    # 自动化脚本页面
    path('scripts/', TemplateView.as_view(template_name='scripts/list.html', extra_context={'active_page': 'scripts'}), name='scripts-page'),
    
    # 测试数据页面
    path('data/', TemplateView.as_view(template_name='data/list.html', extra_context={'active_page': 'data'}), name='data-page'),
    
    # 缺陷管理页面
    path('bugs/', TemplateView.as_view(template_name='bugs/list.html', extra_context={'active_page': 'bugs'}), name='bugs-page'),
    
    # AI 功能页面
    path('ai/case-gen/', TemplateView.as_view(template_name='ai/case_gen.html', extra_context={'active_page': 'ai_case_gen'}), name='ai-case-gen'),
    path('ai/script-gen/', TemplateView.as_view(template_name='ai/script_gen.html', extra_context={'active_page': 'ai_script_gen'}), name='ai-script-gen'),
    path('ai/fail-analysis/', TemplateView.as_view(template_name='ai/fail_analysis.html', extra_context={'active_page': 'ai_fail_analysis'}), name='ai-fail-analysis'),
    path('ai/data-gen/', TemplateView.as_view(template_name='ai/data_gen.html', extra_context={'active_page': 'ai_data_gen'}), name='ai-data-gen'),
    
    # 分析页面
    path('risks/', TemplateView.as_view(template_name='risks/dashboard.html', extra_context={'active_page': 'risks'}), name='risks-page'),
    path('assets/search/', TemplateView.as_view(template_name='assets/search.html', extra_context={'active_page': 'assets'}), name='assets-search'),
    path('assets/<uuid:asset_id>/', TemplateView.as_view(template_name='assets/detail.html', extra_context={'active_page': 'assets'}), name='asset-detail-page'),
    
    # ==================== 统一资产 ====================
    path('api/assets/search/', asset_view.AssetSearchView.as_view(), name='asset-search'),
    path('api/assets/<uuid:asset_id>/', asset_view.AssetDetailView.as_view(), name='asset-detail'),
    path('api/assets/<uuid:asset_id>/relations/', asset_view.AssetRelationView.as_view(), name='asset-relations'),
    path('api/assets/relations/', asset_view.AssetRelationView.as_view(), name='asset-relation-create'),
    
    # ==================== 测试用例 ====================
    path('api/cases/', case_view.CaseListView.as_view(), name='case-list'),
    path('api/cases/create/', case_view.CaseCreateView.as_view(), name='case-create'),
    path('api/cases/<uuid:case_id>/', case_view.CaseDetailView.as_view(), name='case-detail'),
    path('api/cases/search/', case_view.CaseSearchView.as_view(), name='case-search'),
    path('api/cases/review/', case_view.CaseReviewView.as_view(), name='case-review'),
    
    # ==================== 自动化脚本 ====================
    path('api/scripts/list/', script_view.ScriptListView.as_view(), name='script-list'),
    path('api/scripts/create/', script_view.ScriptCreateView.as_view(), name='script-create'),
    path('api/scripts/<uuid:script_id>/', script_view.ScriptDetailView.as_view(), name='script-detail'),
    path('api/scripts/heal/', script_view.ScriptHealingView.as_view(), name='script-heal'),
    path('api/scripts/execute/', script_view.BatchScriptExecuteView.as_view(), name='batch-script-execute'),
    path('api/scripts/<uuid:script_id>/executions/', script_view.ScriptExecutionHistoryView.as_view(), name='script-execution-history'),
        
    # ==================== 失败分析 ====================
    path('api/tests/analyze-failure/', analysis_view.FailureAnalysisView.as_view(), name='analyze-failure'),
    
    # ==================== 测试数据 ====================
    path('api/data/generate/', data_view.DataGenerateView.as_view(), name='data-generate'),
    path('api/data/templates/', data_view.DataTemplateCreateView.as_view(), name='data-template-create'),
    path('api/data/templates/<uuid:template_id>/', data_view.DataTemplateUpdateView.as_view(), name='data-template-update'),
    
    # ==================== 缺陷管理 ====================
    path('api/bugs/list/', bug_view.BugListView.as_view(), name='bug-list'),
    path('api/bugs/create/', bug_view.BugCreateView.as_view(), name='bug-create'),
    path('api/bugs/<uuid:bug_id>/', bug_view.BugDetailView.as_view(), name='bug-detail'),
    path('api/bugs/analyze/', bug_view.BugAnalysisView.as_view(), name='bug-analyze'),
    
    # ==================== 风险分析 ====================
    path('api/risks/analysis/', risk_view.RiskAnalysisView.as_view(), name='risk-analysis'),
]