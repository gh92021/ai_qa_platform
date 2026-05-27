from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q
from django.core.paginator import Paginator
from django.utils import timezone
import json

from qa_platform.models import (
    TestAsset, TestCase, AutomationScript, AIGenerationLog,
    Bug, AssetRelation, TestExecution
)
from qa_platform.services.asset_manager import asset_manager
from qa_platform.services.dify_client import ai_service
from qa_platform.view.asset_view import _serialize_asset_summary



class ScriptListView(APIView):
    """脚本列表"""
    
    def get(self, request):
        script_type = request.GET.get('script_type', '')
        language = request.GET.get('language', '')
        framework = request.GET.get('framework', '')
        module = request.GET.get('module', '')
        status = request.GET.get('status', '')
        page = int(request.GET.get('page', 1))
        page_size = int(request.GET.get('page_size', 20))
        
        filters = Q(asset_type='script')
        if module:
            filters &= Q(module__icontains=module)
        if status:
            filters &= Q(status=status)
        else:
            filters &= ~Q(status='archived')
        
        assets = TestAsset.objects.filter(filters)
        script_ids = list(assets.values_list('id', flat=True))
        
        script_filters = Q(asset_id__in=script_ids)
        if script_type:
            script_filters &= Q(script_type=script_type)
        if language:
            script_filters &= Q(language=language)
        if framework:
            script_filters &= Q(framework=framework)
        
        scripts = AutomationScript.objects.filter(script_filters).select_related('asset')
        scripts = scripts.order_by('-asset__updated_at')
        
        paginator = Paginator(scripts, page_size)
        page_obj = paginator.get_page(page)
        
        return Response({
            'results': [_serialize_script_summary(s) for s in page_obj],
            'total': paginator.count,
            'page': page,
            'page_size': page_size,
            'total_pages': paginator.num_pages,
        })


class ScriptCreateView(APIView):
    """脚本创建"""
    
    def post(self, request):
        mode = request.data.get('mode', 'manual')
        if mode == 'ai':
            return self._ai_generate(request)
        else:
            return self._manual_create(request)
    
    def _manual_create(self, request):
        # 人工创建脚本
        fields = ['title', 'module', 'script_type', 'language', 'framework']
        for field in fields:
            if field not in request.data:
                return Response({'error': f'{field} 是必填字段'}, status=400)
        
        try:
            script = asset_manager.create_automation_script(
                title=request.data['title'],
                module=request.data['module'],
                script_type=request.data['script_type'],
                language=request.data['language'],
                framework=request.data['framework'],
                script_content=request.data.get('script_content', ''),
                # created_by=request.user if request.user.is_authenticated else None,
                tags=request.data.get('tags', []),
            )
            
            # 关联测试用例
            case_ids = request.data.get('case_ids', [])
            for case_id in case_ids:
                asset_manager.create_relation(
                    source_id=str(script.asset.id),
                    target_id=case_id,
                    relation_type='tests',
                )
            
            return Response({
                'success': True,
                'script': _serialize_script_detail(script),
            }, status=201)
        except Exception as e:
            return Response({'error': str(e)}, status=500)
    
    def _ai_generate(self, request):
        """AI 生成脚本"""
        case_id = request.data.get('case_id')
        api_doc = request.data.get('api_doc', '')
        script_type = request.data.get('script_type', 'api')
        language = request.data.get('language', 'python')
        framework = request.data.get('framework', 'pytest')
        
        if not case_id and not api_doc:
            return Response({'error': 'case_id 或 api_doc 不能为空'}, status=400)
        
        desc = ''
        if case_id:
            case_detail = asset_manager.get_test_case(case_id)
            case = TestCase.objects.get(asset_id=case_id)
            if not case_detail:
                return Response({'error': '用例不存在'}, status=404)
            content = {'precondition': case.precondition, 'steps': case.steps, 'expected': case.expected}
            case = {'title': case_detail['title'], 'module': case_detail['module']}
            case.update(content)
            desc = json.dumps(case, ensure_ascii=False)
        elif api_doc:
            desc = api_doc
        
        try:
            # 调用 Dify 生成脚本
            result = ai_service.generate_script(
                desc=desc,
                script_type=script_type,
                language=language,
                framework=framework,
            )

            outputs = result.get('outputs', {})
            text = outputs.get('text', outputs.get('code', ''))

            try:
                script_content = json.loads(text)
            except:
                script_content = text
            title = f"Auto_test_{script_type}"
            module = case_detail.get('module', '') if case_id else ''
            
            script = asset_manager.create_automation_script(
                title=title,
                module=module,
                script_type=script_type,
                language=language,
                framework=framework,
                script_content=script_content,
                is_ai_generated=True,
                ai_log={
                    'conversation_id': result.get('conversation_id'),
                    'source_case_id': case_id if case_id else '',
                },
            )
            
            # 关联用例
            if case_id:
                asset_manager.create_relation(
                    source_id=str(script.asset.id),
                    target_id=case_id,
                    relation_type='tests',
                )
            
            return Response({
                'success': True,
                'script': _serialize_script_detail(script),
            })
        except Exception as e:
            return Response({'error': f'AI 生成失败: {str(e)}'}, status=500)


class ScriptDetailView(APIView):
    """脚本详情、更新"""
    
    def get(self, request, script_id):
        try:
            asset = TestAsset.objects.get(id=script_id, asset_type='script')
            script = asset.script
            detail = _serialize_script_detail(script)
            
            relations = asset_manager.get_related_assets(script_id)
            relation_list = []
            for rel in relations:
                if rel['direction'] == 'incoming' and rel['source']['asset_type'] == 'case' \
                or rel['direction'] == 'outgoing' and rel['target']['asset_type'] == 'case':
                    relation_list.append(rel)
            detail['relations'] = relation_list

            return Response(detail)
        except TestAsset.DoesNotExist:
            return Response({'error': '脚本不存在'}, status=404)
    
    def put(self, request, script_id):
        """更新脚本"""
        try:
            asset = TestAsset.objects.get(id=script_id, asset_type='script')
            script = asset.script
        
            updates = {}
            allowed_fields = ['title', 'module', 'tags', 'status',
                            'script_type', 'language', 'framework', 'script_content']
            for field in allowed_fields:
                if field in request.data:
                    updates[field] = request.data[field]

            script = asset_manager.update_script(
                script=script,
                # updated_by=request.user if request.user.is_authenticated else None,
                **updates
            )
            
            case_ids = request.data.get('case_ids', [])
            AssetRelation.objects.filter(
                source_id=str(asset.id),
                relation_type='tests'
            ).delete()
            if case_ids:
                self._update_relation(asset.id, case_ids, 'tests')
            
            detail = _serialize_script_detail(script)
            detail['case_ids'] = case_ids

            return Response({
                'success': True,
                'script': _serialize_script_detail(script),
            })
        except TestAsset.DoesNotExist:
            return Response({'error': '脚本不存在'}, status=404)
        
    def _update_relation(self, source_id, target_ids, relation_type):
        # 更新资产关联关系
        for target_id in target_ids:
            try:
                source_id_str = str(source_id)
                asset_manager.create_relation(
                    source_id=source_id_str,
                    target_id=target_id,
                    relation_type=relation_type,
                )
            except TestAsset.DoesNotExist:
                pass


class ScriptExecutionHistoryView(APIView):
    """脚本执行历史"""
    
    def get(self, request, script_id):
        try:
            asset = TestAsset.objects.get(id=script_id, asset_type='script')
            script = asset.script
        except TestAsset.DoesNotExist:
            return Response({'error': '脚本不存在'}, status=404)
        
        executions = TestExecution.objects.filter(script=script).order_by('-run_time')
        history = []
        for execution in executions:
            history.append({
                'id': str(execution.id),
                'status': execution.status,
                'run_time': execution.run_time.isoformat(),
                'duration_ms': execution.duration_ms,
                'error_log': execution.error_log,
                'env': execution.env,
            })
        
        return Response({
            'script_id': script_id,
            'history': history
        })


class BatchScriptExecuteView(APIView):
    """批量执行脚本"""
    
    def post(self, request):
        script_ids = request.data.get('script_ids', [])
        env = request.data.get('env', 'default')
        
        if not script_ids:
            return Response({'error': 'script_ids 不能为空'}, status=400)
        scripts = AutomationScript.objects.filter(
            asset_id__in=script_ids
        ).select_related('asset')
        
        results = []
        for script in scripts:
            try:
                result = self.execute_script(script, env)
                results.append(result)
            except Exception as e:
                results.append({
                    'script_id': str(script.asset.id),
                    'status': 'error',
                    'error_log': str(e),
                    'run_time': timezone.now().isoformat(),
                    'duration_ms': 0
                })
        
        return Response({
            'success': True,
            'results': results,
            'summary': {
                'total': len(results),
                'passed': len([r for r in results if r['status'] == 'passed']),
                'failed': len([r for r in results if r['status'] == 'failed']),
                'error': len([r for r in results if r['status'] == 'error'])
            }
        })
    
    def execute_script(self, script, env):
        # 执行单个脚本
        import subprocess
        import tempfile
        import os
        import time
        from django.conf import settings
        
        start_time = time.time()
        status = 'passed'
        error_log = ''
        
        try:
            # 将脚本内容写入临时文件
            with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as temp_file:
                temp_file.write(script.script_content)
                temp_file_path = temp_file.name
            
            result = subprocess.run(
                ['python', temp_file_path],
                capture_output=True,
                text=True,
                timeout=300 
            )
            # 删除临时文件
            os.unlink(temp_file_path)
            
            if result.returncode != 0:
                status = 'failed'
                error_log = result.stderr
            else:
                status = 'passed'
                
        except subprocess.TimeoutExpired:
            status = 'error'
            error_log = '脚本执行超时'
        except Exception as e:
            status = 'error'
            error_log = str(e)
        finally:
            try:
                os.unlink(temp_file_path)
            except:
                pass
        
        duration_ms = int((time.time() - start_time) * 1000)
        try:
            execution = TestExecution.objects.create(
                test_case=getattr(script.asset, 'case', None),
                script=script,
                status=status,
                duration_ms=duration_ms,
                error_log=error_log,
                env=env
            )
        except Exception as e:
            print(e)
            pass

        # 更新脚本的执行统计信息
        script.run_count += 1
        if status == 'passed':
            script.success_rate = ((script.success_rate * (script.run_count - 1)) + 100) / script.run_count
        else:
            script.success_rate = (script.success_rate * (script.run_count - 1)) / script.run_count
        script.last_run_status = status
        script.last_run_time = timezone.now()
        script.save()

        return {
            'script_id': str(script.asset.id),
            'script_title': script.asset.title,
            'execution_id': str(execution.id),
            'status': status,
            'error_log': error_log,
            'run_time': execution.run_time.isoformat(),
            'duration_ms': duration_ms
        }

class ScriptHealingView(APIView):
    """脚本自愈"""
    
    def post(self, request):
        script_id = request.data.get('script_id')
        
        if not script_id:
            return Response({'error': 'script_id 不能为空'}, status=400)
        
        try:
            asset = TestAsset.objects.get(id=script_id, asset_type='script')
            script = asset.script
            error_log = script.executions.first().error_log if script.executions.exists() else ''
        except TestAsset.DoesNotExist:
            return Response({'error': '脚本不存在'}, status=404)
        
        try:
            result = ai_service.analyze_failure(
                context=script.script_content,
                error_log=error_log,
                env_info='',
                option="heal",
            )
            outputs = result.get('outputs', {}).get('text', '')
            try:
                outputs = json.loads(outputs)
            except:
                return Response({
                'success': True,
                'script_id': script_id,
                'outputs': outputs,
            })

            fixed_code = outputs.get('script_fix', {}).get('fixed_script', '')
            changes = outputs.get('script_fix', {}).get('diff', '')
            auto_fixable = outputs.get('auto_fixable', False)
            fix_type = outputs.get('fix_type', '')
            
            if auto_fixable and fix_type == 'script_fix' and fixed_code:
                script.script_content = fixed_code
                
                # 记录自愈历史
                healing_history = script.healing_history or []
                healing_history.append({
                    'timestamp': timezone.now().isoformat(),
                    'error': error_log[:500],
                    'changes': changes,
                    'conversation_id': result.get('conversation_id'),
                })
                script.healing_history = healing_history
                script.last_healing_time = timezone.now()
                script.save()
                
                asset.version += 1
                asset.save()
                            
                # 记录 AI 日志
                AIGenerationLog.objects.create(
                    request_type='script_healing',
                    input_data={
                        'error_log': error_log[:500],
                        'asset_id': str(script.asset_id),
                    },
                    output_data=outputs,
                    dify_conversation_id=result.get('conversation_id', ''),
                    tokens_used=result.get('usage', 0),
                )
            
            return Response({
                'success': True,
                'script_id': script_id,
                'outputs': outputs,
            })
        except Exception as e:
            return Response({'error': f'自愈失败: {str(e)}'}, status=500)


def _serialize_script_summary(script):
    # 序列化脚本摘要
    asset = script.asset
    return {
        'id': str(asset.id),
        'title': asset.title,
        'module': asset.module,
        'script_type': script.script_type,
        'language': script.language,
        'framework': script.framework,
        'last_run_status': script.last_run_status,
        'success_rate': script.success_rate,
        'is_ai_generated': asset.is_ai_generated,
        'updated_at': asset.updated_at.isoformat(),
    }


def _serialize_script_detail(script: AutomationScript):
    """序列化脚本详情"""
    return {
        **_serialize_asset_summary(script.asset),
        **script.to_dict(),
    }