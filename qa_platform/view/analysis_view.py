from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
import json

from qa_platform.models import (
    TestAsset, TestCase, AutomationScript, AIGenerationLog,
    Bug, AssetRelation, TestExecution
)
from qa_platform.services.asset_manager import asset_manager
from qa_platform.services.dify_client import ai_service
from qa_platform.view.asset_view import _serialize_asset_summary


class FailureAnalysisView(APIView):
    """失败分析 API"""
    
    def post(self, request):
        error_log = request.data.get('error_log', '')
        asset_id = request.data.get('asset_id', '')
        env_info = request.data.get('environment_info', '')
        
        if not error_log and not asset_id:
            return Response({'error': 'error_log 或 用例/脚本id 不能同时为空'}, status=400)
        
        context = ''
        if asset_id:
            try:
                asset = TestAsset.objects.get(id=asset_id)
                if asset.asset_type == 'script':
                    context = asset.script.script_content
                elif asset.asset_type == 'case':
                    context = asset.title + ''.join([obj['action'] for obj in asset.case.steps])
            except TestAsset.DoesNotExist:
                pass
        
        try:
            result = ai_service.analyze_failure(
                error_log=error_log,
                context=context,
                env_info=env_info,
                option = 'analysis',
            )
            outputs = result.get('outputs', {})
            text = outputs.get('text', '')
            try:
                outputs = json.loads(text)
            except json.JSONDecodeError:
                return Response({
                'success': False,
                'error': f'失败分析异常: {str(e)}',
                'error_type': 'ai_analysis_error',
            }, status=500)

            analysis = {
                'category': outputs.get('category', 'unknown'),
                'root_cause': outputs.get('root_cause', ''),
                'confidence': outputs.get('confidence', 0),
                'suggested_fix': outputs.get('suggested_fix', ''),
                'bug_info': outputs.get('bug_info', {}),
                'raw_output': outputs,
            }
            
            # 记录 AI 日志
            AIGenerationLog.objects.create(
                request_type='fail_analysis',
                input_data={
                    'error_log': error_log[:500],
                    'asset_id': asset_id,
                },
                output_data=outputs,
                dify_conversation_id=result.get('conversation_id', ''),
                tokens_used=result.get('usage', 0),
                # created_by=request.user if request.user.is_authenticated else None,
            )
            
            # 如果有 case_id，记录执行结果
            if asset_id and asset.asset_type == 'case':
                try:
                    test_case = TestCase.objects.get(asset_id=asset_id)
                    TestExecution.objects.create(
                        test_case=test_case,
                        status='failed',
                        error_log=error_log[:2000],
                        ai_analysis=analysis,
                        env=env_info,
                    )
                except TestCase.DoesNotExist:
                    pass
            
        except Exception as e:
            return Response({
                'success': False,
                'error': f'失败分析异常: {str(e)}',
                'error_type': 'ai_analysis_error',
            }, status=500)

        # 自动创建 bug
        create_bug = request.data.get('create_bug', '')
        if create_bug and analysis.get('bug_info'):
            bug_info = analysis['bug_info']
            
            try:
                bug = asset_manager.create_bug(
                    title=bug_info.get('title', '自动创建的缺陷'),
                    module=asset.module,
                    severity=bug_info.get('severity', 'major'),
                    reproduction_steps=bug_info.get('steps', []),
                    actual=bug_info.get('actual', error_log[:500]),
                    expected=bug_info.get('expected', ''),
                    is_ai_generated = True,
                )
                created_bug = {'id': str(bug.asset.id), 'title': bug.asset.title}
                
                # 关联到脚本或用例
                asset_manager.create_relation(
                    source_id=str(bug.asset.id),
                    target_id=asset_id,
                    relation_type='related_to',
                )
                analysis['created_bug'] = created_bug
            except Exception:
                pass
            
        return Response({
            'success': True,
            'analysis': analysis,
        })
            
