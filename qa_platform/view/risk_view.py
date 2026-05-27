from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from django.db.models import Q
import json

from qa_platform.models import (
    TestAsset, TestCase, AutomationScript, TestDataTemplate,
    Bug, Requirement, AssetRelation, TestExecution, AIGenerationLog
)
from qa_platform.services.asset_manager import asset_manager
from qa_platform.services.dify_client import ai_service
from qa_platform.services.vector_store import vector_store


class RiskAnalysisView(APIView):
    """风险分析"""
    
    def get(self, request):
        module = request.GET.get('module', '')
        
        # 统计模块的质量数据
        risk_data = {}
        
        if module:
            modules = [module]
        else:
            modules = TestAsset.objects.filter(~Q(status='archived')
            ).values_list('module', flat=True).distinct()
            modules = list(set(module for module in modules if module))

        for mod in modules:
            # 用例数
            case_count = TestAsset.objects.filter(
                Q(asset_type='case') & Q(module=mod) & ~Q(status='archived')
            ).count()
            
            # 缺陷数
            bug_count = TestAsset.objects.filter(
                Q(asset_type='bug') & Q(module=mod) & ~Q(status='archived')
            ).count()
            
            # 高严重度缺陷
            high_severity_bugs = Bug.objects.filter(
                Q(asset__module=mod) & 
                Q(severity__in=['blocker', 'critical']) &
                ~Q(asset__status='archived')
            ).count()
            
            # 最近执行通过率
            recent_executions = TestExecution.objects.filter(
                test_case__asset__module=mod
            ).order_by('-run_time')
            
            total_count = min(recent_executions.count(), 50)
            passed_count = recent_executions.filter(status='passed')[:50].count()
            
            pass_rate = 0
            if total_count > 0:
                pass_rate = round(passed_count / total_count * 100, 1)
            
            # 风险评分
            risk_score = 0
            risk_factors = []
            
            if high_severity_bugs > 0:
                risk_score += min(high_severity_bugs * 15, 40)
                risk_factors.append(f'{high_severity_bugs}个高严重度缺陷')
            
            if pass_rate < 80 and total_count > 0:
                risk_score += 20
                risk_factors.append(f'近期通过率仅{pass_rate}%')
            
            if case_count == 0:
                risk_score += 30
                risk_factors.append('无测试用例覆盖')
            elif case_count < 5:
                risk_score += 10
                risk_factors.append('用例覆盖不足')
            
            risk_level = 'low'
            if risk_score >= 60:
                risk_level = 'critical'
            elif risk_score >= 40:
                risk_level = 'high'
            elif risk_score >= 20:
                risk_level = 'medium'
            
            risk_data[mod] = {
                'case_count': case_count,
                'bug_count': bug_count,
                'high_severity_bugs': high_severity_bugs,
                'recent_pass_rate': pass_rate,
                'risk_score': risk_score,
                'risk_level': risk_level,
                'risk_factors': risk_factors,
            }
        
        return Response({
            'risk_data': risk_data,
            'total_modules': len(modules),
        })